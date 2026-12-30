# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname

from erpnext.stock.doctype.bpak.bpak_plan import get_linked_bpak, validate_packing_variants


class BpAK(Document):
	def validate(self):
		validate_packing_variants(self)
		self._inherit_from_template()
		self._resolve_serial_series()

	def before_update_after_submit(self):
		validate_packing_variants(self)

	def before_submit(self):
		if not self.serial_no:
			self.serial_no = self._issue_serial_no()
		self.status = "Packing"

	def on_cancel(self):
		self.status = "Cancelled"

	def _inherit_from_template(self):
		if not self.bpak_template:
			return
		template = frappe.get_cached_doc("BpAK Template", self.bpak_template)
		self.serial_number_template = template.serial_number_template

	def _resolve_serial_series(self):
		if not self.serial_number_template or not self.bpak_template:
			self.serial_no_series = None
			return
		template = frappe.get_cached_doc("BpAK Template", self.bpak_template)
		snt = frappe.get_doc("Serial Number Template", self.serial_number_template)
		attr_map = {row.attribute: row.attribute_value for row in (template.attributes or [])}
		self.serial_no_series = snt.resolve_series_from_attributes(
			attr_map, context_label=f"BpAK '{self.name or self.bpak_template}'"
		)

	def _issue_serial_no(self):
		if not self.serial_no_series:
			frappe.throw("Cannot issue serial number: serial_no_series is empty.")
		return make_autoname(self.serial_no_series)


@frappe.whitelist()
def get_attribute_values(attribute):
	if not attribute:
		return []
	rows = frappe.db.get_all(
		"Item Attribute Value",
		filters={"parent": attribute, "parenttype": "Item Attribute"},
		fields=["attribute_value"],
		order_by="idx asc",
		limit_page_length=0,
	)
	return [r.attribute_value for r in rows if r.attribute_value]


def create_bpaks_on_so_submit(doc, method=None):
	"""before_submit hook on Sales Order. Link each attached BpAK back to the SO
	(set sales_order, customer) so the BpAK knows which order it serves."""
	if not doc.get("delivered_in_bpaks"):
		return
	if not doc.get("bpaks"):
		return
	for row in doc.bpaks:
		if not row.bpak:
			frappe.throw(f"BpAK row #{row.idx}: BpAK link is required.")
		bpak = get_linked_bpak(row.bpak, doc.name, for_update=True)
		if not bpak.sales_order:
			bpak.db_set("sales_order", doc.name, update_modified=False)
		if not bpak.customer:
			bpak.db_set("customer", doc.customer, update_modified=False)
		row.serial_no = bpak.serial_no
		row.status = bpak.status


@frappe.whitelist(methods=["POST"])
def create_and_attach(
	bpak_template: str,
	items: str | list[dict],
	sales_order: str | None = None,
	customer: str | None = None,
	selected_variants: str | list[dict] | None = None,
):
	"""Create a new BpAK with planned items and return its name so the caller
	can attach it to a Sales Order's `bpaks` grid."""
	from erpnext.selling.doctype.sales_order.variant_selection import get_editable_order

	order = get_editable_order(sales_order)
	items = [item for item in (frappe.parse_json(items) or []) if item.get("item_code")]
	if not bpak_template:
		frappe.throw("BpAK Template is required.")
	if not items:
		frappe.throw("At least one planned item is required.")
	bpak = frappe.new_doc("BpAK")
	bpak.bpak_template = bpak_template
	bpak.customer = order.customer if order else customer
	bpak.sales_order = sales_order
	for variant in frappe.parse_json(selected_variants) or []:
		bpak.append(
			"selected_variants", {field: variant.get(field) for field in ("item_code", "qty", "packing_mode")}
		)
	for it in items:
		bpak.append(
			"planned_items",
			{
				"item_code": it.get("item_code"),
				"qty": it.get("qty") or 1,
				"uom": it.get("uom"),
				"selected_variant": it.get("selected_variant"),
			},
		)
	bpak.insert()
	bpak.submit()
	return {
		"name": bpak.name,
		"serial_no": bpak.serial_no,
		"status": bpak.status,
		"planned_items": [{"item_code": p.item_code, "qty": p.qty, "uom": p.uom} for p in bpak.planned_items],
	}


@frappe.whitelist()
def refresh_bpak_aggregates(sales_order: str):
	"""Refresh packing counts without changing the commercial order quantities."""
	so = frappe.get_doc("Sales Order", sales_order, check_permission="write")
	if not so.get("bpaks"):
		return {"updated": 0}

	for row in so.bpaks:
		if not row.bpak:
			continue
		pkgs = frappe.get_all(
			"Package",
			filters={"bpak": row.bpak, "docstatus": ["<", 2]},
			fields=["name", "status"],
		)
		item_total = 0
		if pkgs:
			pkg_names = [p.name for p in pkgs]
			rows = frappe.get_all(
				"Package Item",
				filters={"parent": ["in", pkg_names], "parenttype": "Package"},
				fields=["qty"],
			)
			item_total = sum(int(item.qty or 0) for item in rows)
		frappe.db.set_value(
			row.doctype,
			row.name,
			{"package_count": len(pkgs), "item_count": item_total},
			update_modified=False,
		)
	return {"updated": len(so.bpaks)}


@frappe.whitelist()
def get_packed_summary(bpak_name):
	"""Return per-package item breakdown plus packed/planned totals for a BpAK."""
	if not bpak_name:
		return {"packages": [], "packed_total": 0, "planned_total": 0}

	planned = frappe.get_all(
		"BpAK Planned Item",
		filters={"parent": bpak_name, "parenttype": "BpAK"},
		fields=["item_code", "qty"],
	)
	planned_total = sum(int(p.qty or 0) for p in planned)

	pkgs = frappe.get_all(
		"Package",
		filters={"bpak": bpak_name, "docstatus": ["<", 2]},
		fields=["name", "status"],
		order_by="creation asc",
	)
	packages = []
	packed_total = 0
	if pkgs:
		rows = frappe.get_all(
			"Package Item",
			filters={"parent": ["in", [p.name for p in pkgs]], "parenttype": "Package"},
			fields=["parent", "item_code", "item_name", "qty", "serial_no"],
			order_by="parent asc, idx asc",
		)
		grouped = {}
		for r in rows:
			grouped.setdefault(r.parent, []).append(
				{
					"item_code": r.item_code,
					"item_name": r.item_name,
					"qty": int(r.qty or 0),
					"serial_no": r.serial_no,
				}
			)
			packed_total += int(r.qty or 0)
		for p in pkgs:
			packages.append(
				{
					"name": p.name,
					"status": p.status,
					"items": grouped.get(p.name, []),
				}
			)

	return {
		"packages": packages,
		"packed_total": packed_total,
		"planned_total": planned_total,
	}


def update_status_from_package(bpak_name):
	"""Recompute BpAK status based on linked Packages. Called from Package hooks."""
	if not bpak_name:
		return
	bpak = frappe.get_doc("BpAK", bpak_name)
	if bpak.docstatus != 1:
		return

	packages = frappe.get_all(
		"Package",
		filters={"bpak": bpak_name, "docstatus": ["<", 2]},
		fields=["status"],
	)
	if not packages:
		new_status = "Packing"
	elif all(p.status == "Shipped" for p in packages):
		new_status = "Shipped"
	elif all(p.status in ("Packed", "Shipped") for p in packages):
		new_status = "Packed"
	else:
		new_status = "Packing"

	if bpak.status != new_status:
		frappe.db.set_value("BpAK", bpak_name, "status", new_status)

	if bpak.sales_order:
		from erpnext.selling.doctype.sales_order.progress import update_so_progress

		update_so_progress(bpak.sales_order)
