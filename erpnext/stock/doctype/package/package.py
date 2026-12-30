import frappe
from frappe import _
from frappe.model.document import Document


class Package(Document):
	def after_insert(self):
		self.db_set("box_barcode", self.name)

	def validate(self):
		self.validate_duplicate_serial_nos()
		self._validate_serial_required()
		self._validate_template_active()
		self._validate_bpak()
		self._validate_pallet()
		if self.docstatus == 0:
			self.status = "Draft"

	def _validate_pallet(self):
		if not self.pallet:
			return
		pallet_status = frappe.db.get_value("Pallet", self.pallet, "status")
		if pallet_status == "Cancelled":
			frappe.throw(_("Pallet {0} is cancelled").format(self.pallet))

	def _validate_template_active(self):
		if not self.packing_template:
			return
		is_active = frappe.db.get_value("Packing Template", self.packing_template, "is_active")
		if not is_active:
			frappe.throw(
				_("Packing Template {0} is inactive and cannot be used.").format(self.packing_template)
			)

	def _validate_serial_required(self):
		missing = []
		for row in self.items:
			if not row.item_code:
				continue
			if row.serial_no:
				continue
			if frappe.db.get_value("Item", row.item_code, "has_serial_no"):
				missing.append(f"#{row.idx} {row.item_code}")
		if missing:
			frappe.throw(_("Serial No is required for: {0}").format(", ".join(missing)))

	def _validate_bpak(self):
		if self.packing_template and not self.bpak:
			if frappe.db.get_value("Packing Template", self.packing_template, "bpak_required"):
				frappe.throw(
					_("Packing Template {0} requires a BpAK to be selected.").format(self.packing_template)
				)
		if not self.bpak:
			return
		bpak_status, bpak_so = frappe.db.get_value("BpAK", self.bpak, ["docstatus", "sales_order"]) or (
			None,
			None,
		)
		if bpak_status is None:
			frappe.throw(_("BpAK {0} not found").format(self.bpak))
		if bpak_status == 2:
			frappe.throw(_("BpAK {0} is cancelled").format(self.bpak))
		if self.sales_order and bpak_so and self.sales_order != bpak_so:
			frappe.throw(
				_("Package Sales Order {0} does not match BpAK Sales Order {1}").format(
					self.sales_order, bpak_so
				)
			)
		planned = {
			r[0]: float(r[1] or 0)
			for r in frappe.db.sql(
				"SELECT item_code, SUM(qty) FROM `tabBpAK Planned Item` WHERE parent=%s GROUP BY item_code",
				self.bpak,
			)
		}
		if not planned:
			return

		invalid = sorted({r.item_code for r in self.items if r.item_code and r.item_code not in planned})
		if invalid:
			frappe.throw(_("Items not planned in BpAK {0}: {1}").format(self.bpak, ", ".join(invalid)))

		current_totals = {}
		for r in self.items:
			if not r.item_code:
				continue
			current_totals[r.item_code] = current_totals.get(r.item_code, 0) + float(r.qty or 0)

		other_rows = frappe.db.sql(
			"""
			SELECT pi.item_code, SUM(pi.qty)
			FROM `tabPackage Item` pi
			JOIN `tabPackage` p ON p.name = pi.parent
			WHERE p.bpak=%s AND p.docstatus < 2 AND p.status != 'Cancelled' AND p.name != %s
			GROUP BY pi.item_code
			""",
			(self.bpak, self.name or ""),
		)
		other_totals = {row[0]: float(row[1] or 0) for row in other_rows}

		exceeded = []
		for item_code, qty in current_totals.items():
			planned_qty = planned.get(item_code, 0)
			used = qty + other_totals.get(item_code, 0)
			if used > planned_qty:
				exceeded.append(_("{0}: planned {1}, used {2}").format(item_code, planned_qty, used))
		if exceeded:
			frappe.throw(
				_("Quantity exceeds BpAK {0} planned amount: {1}").format(self.bpak, "; ".join(exceeded))
			)

	def before_submit(self):
		if not self.items:
			frappe.throw(_("Cannot submit an empty Package. Add items first."))
		self._validate_qc_and_operation()

	def _validate_qc_and_operation(self):
		missing_qi = []
		missing_jc = []
		for row in self.items:
			if not row.serial_no:
				continue
			if self.auto_pass_qc and not serial_has_qc(row.serial_no):
				missing_qi.append(row.serial_no)
			if self.operation and not serial_has_operation(row.serial_no, self.operation):
				missing_jc.append(row.serial_no)

		if missing_qi:
			frappe.throw(
				_(
					"Auto-pass QC is enabled but serials have neither a draft nor a passed"
					" Quality Inspection: {0}"
				).format(", ".join(missing_qi))
			)
		if missing_jc:
			frappe.throw(
				_("No open or finished Job Card with operation {0} found for serials: {1}").format(
					self.operation, ", ".join(missing_jc)
				)
			)

	def on_submit(self):
		if self.auto_pass_qc:
			self._apply_qc_pass()
		if self.operation:
			self._finish_operations()
		self.db_set("status", "Packed")
		from erpnext.stock.package_shipping import link_shipped_on_submit

		if link_shipped_on_submit(self):
			self.reload()
		self._update_bpak_status()

	def _apply_qc_pass(self):
		touched_qis = set()
		source_prs = set()

		for row in self.items:
			if not row.serial_no:
				continue
			match = frappe.db.sql(
				"""
				SELECT qse.name AS entry_name, qi.name AS qi_name, qi.reference_name AS pr_name
				FROM `tabQI Serial Entry` qse
				JOIN `tabQuality Inspection` qi ON qi.name = qse.parent
				WHERE qse.serial_no = %s
				  AND qi.docstatus = 0
				  AND qi.reference_type = 'Purchase Receipt'
				LIMIT 1
				""",
				row.serial_no,
				as_dict=True,
			)
			if not match:
				frappe.msgprint(
					_("No draft Quality Inspection found for serial {0}").format(row.serial_no),
					indicator="orange",
					alert=True,
				)
				continue
			m = match[0]
			frappe.db.set_value("QI Serial Entry", m.entry_name, {"scanned": 1, "status": "Pass"})
			row.db_set("quality_inspection", m.qi_name, update_modified=False)
			row.db_set("purchase_receipt", m.pr_name, update_modified=False)
			touched_qis.add(m.qi_name)
			if m.pr_name:
				source_prs.add(m.pr_name)

		if len(source_prs) == 1:
			pr_name = next(iter(source_prs))
			self.db_set("purchase_receipt", pr_name)
			self._link_to_purchase_receipt(pr_name)

		for qi_name in touched_qis:
			pending = frappe.db.count("QI Serial Entry", {"parent": qi_name, "scanned": 0})
			if pending == 0:
				try:
					qi = frappe.get_doc("Quality Inspection", qi_name)
					qi.submit()
				except Exception as e:
					frappe.log_error(title="Auto-submit QI from Package", message=str(e))

	def _finish_operations(self):
		from frappe.utils import add_to_date, now_datetime

		for row in self.items:
			if not row.serial_no:
				continue
			jc_name = frappe.db.get_value(
				"Job Card",
				{"serial_no": row.serial_no, "operation": self.operation, "docstatus": 0},
				"name",
			)
			if not jc_name:
				continue
			try:
				jc = frappe.get_doc("Job Card", jc_name)
				to_time = now_datetime()
				from_time = add_to_date(to_time, minutes=-1)
				remaining = (jc.for_quantity or 0) - (jc.total_completed_qty or 0)
				if remaining <= 0:
					remaining = jc.for_quantity or 1
				jc.append(
					"time_logs",
					{
						"from_time": from_time,
						"to_time": to_time,
						"completed_qty": remaining,
						"time_in_mins": 1,
					},
				)
				jc.save(ignore_permissions=True)
				jc.submit()
			except Exception as e:
				frappe.log_error(title="Auto-finish Job Card from Package", message=str(e))

	def _link_to_purchase_receipt(self, pr_name):
		exists = frappe.db.exists(
			"Purchase Receipt Package",
			{"parent": pr_name, "parenttype": "Purchase Receipt", "package": self.name},
		)
		if exists:
			return
		max_idx = frappe.db.sql(
			"""SELECT COALESCE(MAX(idx), 0) FROM `tabPurchase Receipt Package`
			   WHERE parent=%s AND parenttype='Purchase Receipt' AND parentfield='packages'""",
			pr_name,
		)[0][0]
		row = frappe.get_doc(
			{
				"doctype": "Purchase Receipt Package",
				"parent": pr_name,
				"parenttype": "Purchase Receipt",
				"parentfield": "packages",
				"idx": max_idx + 1,
				"package": self.name,
			}
		)
		row.db_insert()

	def before_update_after_submit(self):
		if not self.flags.unpacking_items:
			stored = frappe.db.count("Package Item", {"parent": self.name, "parenttype": "Package"})
			if len(self.items) < stored:
				frappe.throw(_('Use "Unpack Selected" to take items out of a submitted Package'))
		if self.status != "Packed":
			return
		if not any(row.item_code for row in self.items):
			frappe.throw(
				_("A packed Package cannot be left empty. Unpack it instead of removing every item.")
			)

	def on_update_after_submit(self):
		self._update_bpak_status()

	def on_cancel(self):
		if self.status == "Shipped":
			frappe.throw(_("Cannot cancel Package {0}: it is already shipped").format(self.name))
		if self.shipment:
			frappe.throw(_("Cannot cancel a Package linked to Shipment {0}").format(self.shipment))
		self.db_set("status", "Cancelled")
		self._update_bpak_status()

	def _update_bpak_status(self):
		if self.bpak:
			from erpnext.stock.doctype.bpak.bpak import update_status_from_package

			update_status_from_package(self.bpak)
		if self.sales_order:
			from erpnext.selling.doctype.sales_order.progress import update_so_progress

			update_so_progress(self.sales_order)

	def on_trash(self):
		if self.purchase_receipt:
			frappe.throw(
				_("Cannot delete Package {0} because it is linked to Purchase Receipt {1}").format(
					self.name, self.purchase_receipt
				)
			)
		if self.shipment:
			frappe.throw(
				_("Cannot delete Package {0} because it is linked to Shipment {1}").format(
					self.name, self.shipment
				)
			)

	def validate_duplicate_serial_nos(self):
		serial_nos = [row.serial_no for row in self.items if row.serial_no]
		if not serial_nos:
			return

		seen = set()
		for sn in serial_nos:
			if sn in seen:
				frappe.throw(_("Duplicate serial number {0} in this package").format(sn))
			seen.add(sn)

		existing = frappe.db.sql(
			"""
			SELECT pbi.serial_no, pb.name
			FROM `tabPackage Item` pbi
			JOIN `tabPackage` pb ON pb.name = pbi.parent
			WHERE pbi.serial_no IN %(serial_nos)s
			AND pb.name != %(current)s
			AND pb.docstatus = 1
			AND pb.status NOT IN ('Cancelled', 'Shipped')
			""",
			{"serial_nos": serial_nos, "current": self.name or ""},
			as_dict=True,
		)

		if existing:
			msg = ", ".join([f"{e.serial_no} (in {e.name})" for e in existing])
			frappe.throw(_("Serial numbers already packed: {0}").format(msg))


def unlink_packages_from_purchase_receipt(doc, method=None):
	"""Clear Package links before PR cancel/delete so the link check passes."""
	frappe.db.sql(
		"UPDATE `tabPackage` SET purchase_receipt = NULL WHERE purchase_receipt = %s",
		doc.name,
	)
	frappe.db.sql(
		"UPDATE `tabPackage Item` SET purchase_receipt = NULL WHERE purchase_receipt = %s",
		doc.name,
	)
	frappe.db.sql(
		"""UPDATE `tabQuality Inspection` SET reference_type = NULL, reference_name = NULL
		   WHERE reference_type = 'Purchase Receipt' AND reference_name = %s""",
		doc.name,
	)


@frappe.whitelist()
def get_package_details(box_barcode):
	pkg_name = frappe.db.get_value(
		"Package",
		{"box_barcode": box_barcode, "docstatus": 1},
		"name",
	)
	if not pkg_name:
		frappe.throw(_("No submitted Package found for barcode {0}").format(box_barcode))

	pkg = frappe.get_doc("Package", pkg_name)
	return {
		"name": pkg.name,
		"box_template": pkg.box_template,
		"length": pkg.length,
		"width": pkg.width,
		"height": pkg.height,
		"gross_weight": pkg.gross_weight or pkg.tare_weight,
		"status": pkg.status,
		"shipment": pkg.shipment,
		"items": [{"item_code": r.item_code, "serial_no": r.serial_no, "qty": r.qty} for r in pkg.items],
	}


@frappe.whitelist()
def add_package_to_purchase_receipt(package_name, purchase_receipt):
	if not frappe.db.exists("Package", package_name):
		resolved = frappe.db.get_value("Package", {"box_barcode": package_name}, "name")
		if not resolved:
			frappe.throw(_("No Package found for {0}").format(package_name))
		package_name = resolved

	pkg = frappe.get_doc("Package", package_name)
	if pkg.docstatus != 1:
		frappe.throw(_("Package {0} must be submitted first").format(package_name))

	if not frappe.db.exists("Purchase Receipt", purchase_receipt):
		frappe.throw(_("Purchase Receipt {0} not found").format(purchase_receipt))

	if frappe.db.exists(
		"Purchase Receipt Package",
		{"parent": purchase_receipt, "parenttype": "Purchase Receipt", "package": package_name},
	):
		return {"message": _("Package {0} already linked to {1}").format(package_name, purchase_receipt)}

	max_idx = frappe.db.sql(
		"""SELECT COALESCE(MAX(idx), 0) FROM `tabPurchase Receipt Package`
		   WHERE parent=%s AND parenttype='Purchase Receipt' AND parentfield='packages'""",
		purchase_receipt,
	)[0][0]
	row = frappe.get_doc(
		{
			"doctype": "Purchase Receipt Package",
			"parent": purchase_receipt,
			"parenttype": "Purchase Receipt",
			"parentfield": "packages",
			"idx": max_idx + 1,
			"package": package_name,
		}
	)
	row.db_insert()
	if not pkg.purchase_receipt:
		pkg.db_set("purchase_receipt", purchase_receipt)
	return {"message": _("Package {0} added to {1}").format(package_name, purchase_receipt)}


@frappe.whitelist()
def add_package_to_shipment(package_name, shipment_name):
	if not frappe.db.exists("Package", package_name):
		resolved = frappe.db.get_value("Package", {"box_barcode": package_name}, "name")
		if not resolved:
			frappe.throw(_("No Package found for {0}").format(package_name))
		package_name = resolved

	pkg = frappe.get_doc("Package", package_name)
	if pkg.docstatus != 1:
		frappe.throw(_("Package {0} must be submitted first").format(package_name))
	if pkg.shipment:
		frappe.throw(_("Package {0} is already linked to Shipment {1}").format(package_name, pkg.shipment))

	shipment = frappe.get_doc("Shipment", shipment_name)
	if shipment.docstatus != 0:
		frappe.throw(_("Shipment {0} must be in Draft to add packages").format(shipment_name))

	shipment.append(
		"shipment_parcel",
		{
			"length": pkg.length,
			"width": pkg.width,
			"height": pkg.height,
			"weight": pkg.gross_weight or pkg.tare_weight or 0,
			"count": 1,
		},
	)
	shipment.save()

	pkg.db_set("shipment", shipment_name)
	pkg.db_set("status", "Shipped")
	if pkg.bpak:
		from erpnext.stock.doctype.bpak.bpak import update_status_from_package

		update_status_from_package(pkg.bpak)

	return {"message": _("Package {0} added to Shipment {1}").format(package_name, shipment_name)}


def serial_has_qc(serial_no):
	"""True when the serial has a draft QI to pass, or already passed one earlier.

	A serial that was packed once keeps its quality result: after the box is
	unpacked the serial can be repacked without a fresh inspection.
	"""
	return bool(
		frappe.db.sql(
			"""SELECT 1 FROM `tabQI Serial Entry` qse
			   JOIN `tabQuality Inspection` qi ON qi.name = qse.parent
			   WHERE qse.serial_no = %s
			     AND (
			       (qi.docstatus = 0 AND qi.reference_type = 'Purchase Receipt')
			       OR (qi.docstatus = 1 AND qse.status = 'Pass')
			     )
			   LIMIT 1""",
			serial_no,
		)
	)


def serial_has_operation(serial_no, operation):
	"""True when an open Job Card exists for the operation, or one is already finished."""
	return bool(
		frappe.db.exists(
			"Job Card",
			{"serial_no": serial_no, "operation": operation, "docstatus": ["in", [0, 1]]},
		)
	)


def _resolve_package(package_name):
	if frappe.db.exists("Package", package_name):
		return package_name
	resolved = frappe.db.get_value("Package", {"box_barcode": package_name}, "name")
	if not resolved:
		frappe.throw(_("No Package found for {0}").format(package_name))
	return resolved


def _unlink_package_rows(package_name):
	"""Drop child rows in other documents that point at this package."""
	for child_doctype in ("Sales Order Package", "Delivery Note Package", "Purchase Receipt Package"):
		frappe.db.sql(
			f"DELETE FROM `tab{child_doctype}` WHERE package = %s",
			package_name,
		)


@frappe.whitelist()
def unpack_package(package_name, employee=None):
	"""Empty a packed box: cancel the Package and free its serials for repacking.

	The item rows stay on the cancelled document as the record of what the box
	held. Quality Inspections and Job Cards finished while packing are kept —
	the result belongs to the serial, not to the box.
	"""
	package_name = _resolve_package(package_name)
	pkg = frappe.get_doc("Package", package_name)

	if pkg.docstatus == 2:
		frappe.throw(_("Package {0} is already unpacked or cancelled").format(package_name))
	if pkg.docstatus != 1:
		frappe.throw(_("Package {0} must be submitted first").format(package_name))
	if pkg.status == "Shipped":
		frappe.throw(_("Package {0} is already shipped and cannot be unpacked").format(package_name))

	serials = [row.serial_no for row in pkg.items if row.serial_no]
	item_count = len(pkg.items)
	previous_links = {
		"sales_order": pkg.sales_order,
		"bpak": pkg.bpak,
		"pallet": pkg.pallet,
		"shipment": pkg.shipment,
		"delivery_note": pkg.delivery_note,
		"purchase_receipt": pkg.purchase_receipt,
	}

	for fieldname in previous_links:
		if previous_links[fieldname]:
			pkg.db_set(fieldname, None, update_modified=False)
	_unlink_package_rows(package_name)

	pkg.reload()
	pkg.flags.ignore_links = True
	pkg.flags.ignore_permissions = True
	pkg.cancel()
	pkg.db_set("status", "Unpacked")

	pkg.add_comment(
		"Comment",
		_("Unpacked by {0}. Serials released: {1}").format(
			employee or frappe.session.user, ", ".join(serials) or "-"
		),
	)

	if previous_links["sales_order"]:
		from erpnext.selling.doctype.sales_order.progress import update_so_progress

		update_so_progress(previous_links["sales_order"])
	if previous_links["bpak"]:
		from erpnext.stock.doctype.bpak.bpak import update_status_from_package

		update_status_from_package(previous_links["bpak"])

	return {
		"package": package_name,
		"serials": serials,
		"item_count": item_count,
		"unlinked": {k: v for k, v in previous_links.items() if v},
	}


@frappe.whitelist()
def unpack_packages(package_names, employee=None):
	"""Unpack several boxes; returns per-package result and collected errors."""
	if isinstance(package_names, str):
		import json

		try:
			package_names = json.loads(package_names)
		except ValueError:
			package_names = [package_names]

	done = []
	errors = []
	for name in package_names:
		try:
			done.append(unpack_package(name, employee=employee))
		except Exception as ex:
			errors.append(f"{name}: {ex}")
	return {
		"unpacked": done,
		"serial_count": sum(len(d["serials"]) for d in done),
		"errors": errors,
	}


@frappe.whitelist()
def unpack_items(package_name, row_names):
	"""Take the chosen item rows out of a packed box.

	Each row leaves `items` (so its serial is free for repacking) and is
	recorded in `unpacked_items`, so the box shows what is still inside and
	what was taken out.
	"""
	import json

	if isinstance(row_names, str):
		row_names = json.loads(row_names)
	row_names = set(row_names or [])
	if not row_names:
		frappe.throw(_("Select at least one item to unpack"))

	pkg = frappe.get_doc("Package", _resolve_package(package_name))
	if pkg.docstatus != 1 or pkg.status != "Packed":
		frappe.throw(_("Only a packed Package can have items unpacked"))
	if pkg.shipment:
		frappe.throw(_("Package {0} is linked to Shipment {1}").format(pkg.name, pkg.shipment))

	pkg.flags.unpacking_items = True
	chosen = [row for row in pkg.items if row.name in row_names]
	if len(chosen) != len(row_names):
		frappe.throw(_("Some selected rows are no longer in this Package. Reload and try again."))
	if len(chosen) >= len(pkg.items):
		frappe.throw(_("A packed Package cannot be left empty. Unpack it instead of removing every item."))

	now = frappe.utils.now_datetime()
	labels = []
	for row in chosen:
		pkg.append(
			"unpacked_items",
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"serial_no": row.serial_no,
				"batch_no": row.batch_no,
				"qty": row.qty,
				"unpacked_on": now,
				"unpacked_by": frappe.session.user,
			},
		)
		labels.append(row.serial_no or row.item_code)
		pkg.remove(row)

	pkg.save()
	pkg.add_comment("Comment", _("Unpacked {0} by {1}").format(", ".join(labels), frappe.session.user))
	return {"unpacked": labels, "left": len(pkg.items)}
