from collections import defaultdict
from urllib.parse import unquote, urlsplit

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import (
	cint,
	escape_html,
	flt,
	get_link_to_form,
	nowdate,
	sanitize_html,
	strip_html,
	validate_phone_number,
)

PREPAID_PURCHASE_NOTE = (
	"The materials have already been purchased. Review the attached receipts and verify suppliers and prices."
)
LOCKED_WORKFLOW_STATES = {"Перевірка підрозділу", "Фінальне погодження", "Погоджено"}
COMPLETED_PROCUREMENT_STATUS = "Завершено"
SERVER_MANAGED_PROGRESS_FIELDS = (
	"per_billed",
	"per_paid",
	"payment_invoice_count",
	"payment_receipt_count",
	"payment_receipts_progress",
	"procurement_completion_status",
)


class ConsolidatedPurchaseOrder(Document):
	def onload(self):
		from erpnext.buying.doctype.consolidated_purchase_order.delivery import (
			can_add_shipment,
			can_remove_shipment,
		)

		self.set_onload("can_add_shipment", can_add_shipment(self))
		self.set_onload("can_remove_shipment", can_remove_shipment(self))

	def validate(self):
		from erpnext.buying.doctype.consolidated_purchase_order.delivery import validate_shipments
		from erpnext.buying.procurement_item_likes import preserve_item_likes

		preserve_item_likes(self)
		self._validate_locked_workflow_state()
		self._set_company_currency()
		self._set_ceo_approval_threshold()
		self._set_material_request()
		self._set_procurement_users()
		self._set_prepaid_purchase_note()
		self._apply_default_supplier()
		self._calculate_totals()
		self._validate_items()
		self._validate_supplier_invoices()
		self._validate_delivery_notes()
		validate_shipments(self)
		self._validate_material_request_uniqueness()

	def _validate_locked_workflow_state(self):
		before = self.get_doc_before_save()
		if (
			frappe.session.user != "Administrator"
			and before
			and before.workflow_state in LOCKED_WORKFLOW_STATES
			and self.workflow_state == before.workflow_state
		):
			frappe.throw(
				_("The consolidated order cannot be edited while it is under approval."),
				title=_("Document is read-only"),
			)

	def _validate_material_request_uniqueness(self):
		from erpnext.buying.procurement_order_reuse import validate_consolidated_request_quantities

		validate_consolidated_request_quantities(self)

	def on_submit(self):
		self.create_purchase_orders()

	def after_insert(self):
		from erpnext.buying.supplier_invoice_upload import finalize_draft_supplier_invoices

		finalize_draft_supplier_invoices(self)

	def before_update_after_submit(self):
		before = self.get_doc_before_save()
		if not before:
			return

		if before.procurement_completion_status == COMPLETED_PROCUREMENT_STATUS:
			frappe.throw(
				_("The consolidated order cannot be changed after procurement is completed."),
				title=_("Document is read-only"),
			)

		if self._delivery_notes_changed(before):
			from erpnext.buying.procurement_document_details import can_add_delivery_note

			if not can_add_delivery_note(before):
				frappe.throw(
					_("Only buyers or treasurers can change delivery notes."),
					title=_("Not Permitted"),
				)
			self._validate_delivery_notes()

		# Procurement progress is synchronized in the background without changing the
		# document timestamp. Preserve its current database values when an older open
		# form saves an allowed delivery-note change.
		for fieldname in SERVER_MANAGED_PROGRESS_FIELDS:
			self.set(fieldname, before.get(fieldname))

	def _delivery_notes_changed(self, before):
		def row_values(doc):
			return [
				(row.name, row.supplier, row.delivery_note_file, row.delivery_note_document)
				for row in (doc.delivery_notes or [])
			]

		return row_values(self) != row_values(before)

	def before_cancel(self):
		linked_orders = self.get_linked_purchase_orders(submitted_only=True)
		if linked_orders:
			frappe.throw(
				_("Cancel the linked Purchase Orders before cancelling this consolidated order: {0}").format(
					", ".join(linked_orders)
				)
			)

	def _set_company_currency(self):
		if self.company:
			self.currency = frappe.get_cached_value("Company", self.company, "default_currency")

	def _set_ceo_approval_threshold(self):
		from erpnext.buying.procurement_final_approval import get_approval_threshold

		previous = self.get_doc_before_save()
		if previous and previous.workflow_state in {"Фінальне погодження", "Погоджено", "Проведено"}:
			self.ceo_approval_threshold = previous.ceo_approval_threshold
		else:
			self.ceo_approval_threshold = get_approval_threshold()

	def _set_material_request(self):
		material_requests = {row.material_request for row in self.items if row.material_request}
		self.material_request = next(iter(material_requests)) if len(material_requests) == 1 else None

	def _set_procurement_users(self):
		before = self.get_doc_before_save()
		if before and before.initiator_user and self.initiator_user != before.initiator_user:
			frappe.throw(_("The lead buyer cannot be changed after the consolidated order is created."))
		if not self.initiator_user:
			self.initiator_user = self.owner or frappe.session.user

		material_requests = sorted({row.material_request for row in self.items if row.material_request})
		if material_requests:
			requests = frappe.get_all(
				"Material Request",
				filters={"name": ["in", material_requests]},
				fields=["owner", "custom_procurement_initiator_user"],
				order_by="creation asc",
			)
			initiators = [
				row.custom_procurement_initiator_user or row.owner
				for row in requests
				if row.custom_procurement_initiator_user or row.owner
			]
			self.request_initiator_user = initiators[0] if initiators else None

		if not self.request_initiator_user and (
			self.docstatus != 0 or self.workflow_state not in {None, "Чернетка", "Потребує доопрацювання"}
		):
			frappe.throw(_("Select the initiator user for this consolidated order."))

	def _set_prepaid_purchase_note(self):
		self.prepaid_purchase_note = _(PREPAID_PURCHASE_NOTE) if self.items_already_purchased else None

	def _apply_default_supplier(self):
		if not self.set_supplier:
			return
		for row in self.items:
			if not row.supplier:
				row.supplier = self.set_supplier

	def _calculate_totals(self):
		self.total_qty = 0
		self.grand_total = 0
		for row in self.items:
			row.amount = flt(row.qty) * flt(row.rate)
			self.total_qty += flt(row.qty)
			self.grand_total += flt(row.amount)

	def _validate_items(self):
		if not self.items:
			frappe.throw(_("Add at least one item."))

		allowed_supplier_pairs = {}
		for row in self.items:
			if not row.supplier:
				frappe.throw(_("Row {0}: Supplier is required.").format(row.idx))
			if not row.related_supplier:
				frappe.throw(_("Row {0}: Company is required.").format(row.idx))
			allowed = allowed_supplier_pairs.setdefault(
				row.supplier, set(get_allowed_related_supplier_names(row.supplier))
			)
			if row.related_supplier not in allowed:
				frappe.throw(
					_(
						"Row {0}: A different Company can only be selected when the Supplier is a Private Entrepreneur and cooperates with it."
					).format(row.idx)
				)
			if (
				row.item_code
				and frappe.get_cached_value("Item", row.item_code, "is_stock_item")
				and not row.warehouse
			):
				frappe.throw(
					_("Row #{1}: Warehouse is mandatory for stock Item {0}").format(
						frappe.bold(row.item_code), row.idx
					)
				)
			if flt(row.qty) <= 0:
				frappe.throw(_("Row {0}: Quantity must be greater than zero.").format(row.idx))
			if flt(row.rate) < 0:
				frappe.throw(_("Row {0}: Rate cannot be negative.").format(row.idx))
			if not row.schedule_date:
				frappe.throw(_("Row {0}: Required By date is required.").format(row.idx))

	def _validate_supplier_invoices(self):
		allowed_suppliers = {row.supplier for row in self.items if row.supplier}
		for row in self.supplier_invoices:
			row.invoice_document = self._get_supplier_invoice_file_name(row.invoice_pdf)
			if not row.invoice_pdf:
				frappe.throw(_("Row {0}: Attach a PDF receipt.").format(row.idx))
			if not row.supplier:
				frappe.throw(_("Row {0}: Supplier is required for the purchase receipt.").format(row.idx))
			if row.supplier not in allowed_suppliers:
				frappe.throw(_("Row {0}: Select a supplier used in the order items.").format(row.idx))
			if not urlsplit(row.invoice_pdf).path.lower().endswith(".pdf"):
				frappe.throw(
					_("The supplier invoice must be a PDF file."),
					title=_("Unsupported File Format"),
				)

	def _validate_delivery_notes(self):
		if not self.delivery_notes:
			return
		if self.docstatus != 1:
			frappe.throw(_("Delivery notes can be added after the consolidated order is submitted."))

		allowed_suppliers = {row.supplier for row in self.items if row.supplier}
		for row in self.delivery_notes:
			row.delivery_note_document = self._get_supplier_invoice_file_name(row.delivery_note_file)
			if not row.delivery_note_file:
				frappe.throw(_("Row {0}: Attach a delivery note file.").format(row.idx))
			if row.supplier not in allowed_suppliers:
				frappe.throw(_("Row {0}: Select a supplier used in the order items.").format(row.idx))
			file_path = urlsplit(row.delivery_note_file).path.lower()
			if not file_path.endswith((".pdf", ".zip")):
				frappe.throw(
					_("The delivery note must be a PDF or ZIP file."),
					title=_("Unsupported File Format"),
				)

	@staticmethod
	def _get_supplier_invoice_file_name(file_url):
		if not file_url:
			return None
		return unquote(urlsplit(file_url).path.rsplit("/", 1)[-1])

	def create_purchase_orders(self):
		groups = defaultdict(list)
		for row in self.items:
			if not row.purchase_order:
				groups[row.supplier].append(row)

		for supplier, rows in groups.items():
			purchase_order = self._make_purchase_order(supplier, rows)
			for source_row, target_row in zip(rows, purchase_order.items, strict=True):
				frappe.db.set_value(
					source_row.doctype,
					source_row.name,
					{
						"purchase_order": purchase_order.name,
						"purchase_order_item": target_row.name,
					},
					update_modified=False,
				)
				source_row.purchase_order = purchase_order.name
				source_row.purchase_order_item = target_row.name

			order_link = get_link_to_form("Purchase Order", purchase_order.name, purchase_order.name)
			self.add_comment(
				"Info",
				text=_("Created and submitted Purchase Order {0} for supplier {1}.").format(
					order_link, escape_html(supplier)
				),
			)

		sync_consolidated_purchase_order_progress(self.name)

	def _make_purchase_order(self, supplier, rows):
		purchase_order = frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"supplier": supplier,
				"company": self.company,
				"transaction_date": self.transaction_date or nowdate(),
				"schedule_date": max(row.schedule_date for row in rows),
				"currency": self.currency,
				"conversion_rate": 1,
				"custom_consolidated_purchase_order": self.name,
				"custom_items_already_purchased": self.items_already_purchased,
				"custom_prepaid_purchase_note": self.prepaid_purchase_note,
			}
		)
		for row in rows:
			purchase_order.append(
				"items",
				{
					"item_code": row.item_code,
					"item_name": row.item_name,
					"description": row.description,
					"qty": row.qty,
					"uom": row.uom,
					"schedule_date": row.schedule_date,
					"warehouse": row.warehouse,
					"rate": row.rate,
					"project": row.project,
					"material_request": row.material_request,
					"material_request_item": row.material_request_item,
					"custom_consolidated_purchase_order_item": row.name,
				},
			)

		purchase_order.flags.ignore_permissions = True
		purchase_order.insert()
		purchase_order.submit()
		return purchase_order

	def get_linked_purchase_orders(self, submitted_only=False):
		filters = {"custom_consolidated_purchase_order": self.name}
		if submitted_only:
			filters["docstatus"] = 1
		return frappe.get_all("Purchase Order", filters=filters, pluck="name")


def get_related_supplier_names(supplier):
	"""Return a supplier itself and every supplier connected to it in either direction."""
	if not supplier:
		return []

	related = {supplier}
	related.update(
		frappe.get_all(
			"Supplier Cooperation",
			filters={"parenttype": "Supplier", "parent": supplier},
			pluck="supplier",
		)
	)
	related.update(
		frappe.get_all(
			"Supplier Cooperation",
			filters={"parenttype": "Supplier", "supplier": supplier},
			pluck="parent",
		)
	)
	return sorted(name for name in related if name)


def get_allowed_related_supplier_names(primary_supplier):
	"""Valid second-column suppliers for a selected first-column supplier."""
	if not primary_supplier:
		return []
	if frappe.db.get_value("Supplier", primary_supplier, "supplier_type") != "Individual":
		return [primary_supplier]
	return get_related_supplier_names(primary_supplier)


def get_allowed_primary_supplier_names(related_supplier):
	"""Valid first-column suppliers when the second column was selected first."""
	if not related_supplier:
		return []

	connected = get_related_supplier_names(related_supplier)
	private_entrepreneurs = frappe.get_all(
		"Supplier",
		filters={"name": ["in", connected], "supplier_type": "Individual"},
		pluck="name",
	)
	return sorted({related_supplier, *private_entrepreneurs})


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_related_supplier_options(
	doctype: str,
	txt: str,
	searchfield: str,
	start: int,
	page_len: int,
	filters: dict | None,
):
	"""Filter either supplier column so only valid Private Entrepreneur pairs can be selected."""
	filters = filters or {}
	reference_supplier = filters.get("reference_supplier")
	target_field = filters.get("target_field")
	supplier_filters = {"disabled": 0}
	if reference_supplier:
		if target_field == "supplier":
			allowed = get_allowed_primary_supplier_names(reference_supplier)
		else:
			allowed = get_allowed_related_supplier_names(reference_supplier)
		supplier_filters["name"] = ["in", allowed]

	like = f"%{txt or ''}%"
	return frappe.get_list(
		"Supplier",
		filters=supplier_filters,
		or_filters=[["name", "like", like], ["supplier_name", "like", like]],
		fields=["name", "supplier_name"],
		order_by="supplier_name asc, name asc",
		limit_start=start,
		limit_page_length=page_len,
		as_list=True,
	)


@frappe.whitelist()
def get_procurement_user_names(users: str | list[str]):
	users = frappe.parse_json(users) if isinstance(users, str) else users
	return {
		user: frappe.get_cached_value("User", user, "full_name") or user
		for user in set(users or [])
		if user and user != "Guest"
	}


@frappe.whitelist()
def get_supplier_contacts(source_name: str | None = None, suppliers: str | list[str] | None = None):
	if source_name:
		doc = frappe.get_doc("Consolidated Purchase Order", source_name)
		doc.check_permission("read")
		supplier_names = sorted({row.supplier for row in doc.items if row.supplier})
	else:
		supplier_names = frappe.parse_json(suppliers) if isinstance(suppliers, str) else suppliers
		supplier_names = sorted(set(supplier_names or []))

	if not supplier_names:
		return []
	rows = frappe.get_list(
		"Supplier",
		filters={"name": ["in", supplier_names]},
		fields=["name", "supplier_name", "supplier_primary_contact"],
		order_by="supplier_name asc, name asc",
		limit_page_length=0,
	)
	contact_names = [row.supplier_primary_contact for row in rows if row.supplier_primary_contact]
	contacts = (
		{
			row.name: row
			for row in frappe.get_all(
				"Contact",
				filters={"name": ["in", contact_names]},
				fields=["name", "email_id", "mobile_no", "phone"],
			)
		}
		if contact_names
		else {}
	)
	identities = {}
	if contact_names and frappe.has_permission("Contact", "read"):
		identities = {
			row.name: row
			for row in frappe.get_list(
				"Contact",
				filters={"name": ["in", contact_names]},
				fields=["name", "full_name", "image", "designation", "department"],
				limit_page_length=0,
			)
		}

	result = []
	can_create_contact = frappe.has_permission("Contact", "create")
	for row in rows:
		contact = contacts.get(row.supplier_primary_contact, {})
		identity = identities.get(row.supplier_primary_contact, {})
		can_add_contact = False
		if not contact and can_create_contact:
			can_add_contact = frappe.has_permission("Supplier", "write", doc=row.name)
		result.append(
			{
				"supplier": row.name,
				"supplier_name": row.supplier_name or row.name,
				"has_contact": row.supplier_primary_contact in contacts,
				"can_add_contact": can_add_contact,
				"contact": identity.get("name"),
				"full_name": identity.get("full_name"),
				"image": identity.get("image"),
				"designation": identity.get("designation"),
				"department": identity.get("department"),
				"email": contact.get("email_id"),
				"phone": contact.get("mobile_no") or contact.get("phone"),
			}
		)
	return result


@frappe.whitelist(methods=["POST"])
def add_supplier_primary_contact(
	supplier: str,
	first_name: str,
	last_name: str | None = None,
	mobile_no: str | None = None,
	email_id: str | None = None,
):
	supplier_doc = frappe.get_doc("Supplier", supplier, for_update=True, check_permission="write")
	if supplier_doc.supplier_primary_contact and frappe.db.get_value(
		"Contact", supplier_doc.supplier_primary_contact, for_update=True
	):
		frappe.throw(_("This supplier already has a primary contact."))

	first_name = (first_name or "").strip()
	if not first_name:
		frappe.throw(_("First Name is required."), frappe.MandatoryError)

	contact = frappe.get_doc(
		{
			"doctype": "Contact",
			"first_name": first_name,
			"last_name": (last_name or "").strip(),
			"is_primary_contact": 1,
			"links": [{"link_doctype": "Supplier", "link_name": supplier_doc.name}],
		}
	)
	if mobile_no := (mobile_no or "").strip():
		validate_phone_number(mobile_no, throw=True)
		contact.add_phone(mobile_no, is_primary_mobile_no=1)
	if email_id := (email_id or "").strip():
		contact.add_email(email_id, is_primary=1)
	contact.insert()

	supplier_doc.supplier_primary_contact = contact.name
	supplier_doc.mobile_no = contact.mobile_no
	supplier_doc.email_id = contact.email_id
	supplier_doc.save()
	return contact.name


@frappe.whitelist()
def get_supplier_invoice_files(
	consolidated_order: str | None = None,
	supplier: str | None = None,
	references: str | list[dict] | None = None,
	include_purchase_invoices: bool = False,
):
	"""Return source supplier invoice files without copying them to downstream documents."""
	contexts = {}
	if consolidated_order and supplier:
		contexts[(consolidated_order, supplier)] = False

	references = frappe.parse_json(references) if isinstance(references, str) else references
	purchase_invoice_names = set()
	direct_files = []
	payment_request_names = set()
	for reference in references or []:
		reference = frappe._dict(reference)
		if reference.reference_doctype == "Purchase Invoice" and reference.reference_name:
			purchase_invoice_names.add(reference.reference_name)
		elif reference.reference_doctype == "Payment Request" and reference.reference_name:
			payment_request_names.add(reference.reference_name)
		elif reference.payment_request:
			payment_request_names.add(reference.payment_request)

	for payment_request_name in payment_request_names:
		payment_request = frappe.get_doc("Payment Request", payment_request_name)
		payment_request.check_permission("read")
		if payment_request.reference_doctype == "Purchase Invoice" and payment_request.reference_name:
			purchase_invoice_names.add(payment_request.reference_name)

	for purchase_invoice_name in purchase_invoice_names:
		purchase_invoice = frappe.get_doc("Purchase Invoice", purchase_invoice_name)
		purchase_invoice.check_permission("read")
		if url := purchase_invoice.get("custom_recurring_invoice_pdf"):
			direct_files.append(
				{
					"supplier": purchase_invoice.supplier,
					"files": [
						{
							"file_name": url.rsplit("/", 1)[-1],
							"file_url": url,
						}
					],
				}
			)
		if purchase_invoice.get("custom_consolidated_purchase_order") and purchase_invoice.supplier:
			contexts[(purchase_invoice.custom_consolidated_purchase_order, purchase_invoice.supplier)] = True

	result = direct_files
	for source_name, supplier_name in sorted(contexts):
		if not contexts[(source_name, supplier_name)]:
			source = frappe.get_doc("Consolidated Purchase Order", source_name)
			source.check_permission("read")
		rows = frappe.get_all(
			"Consolidated Purchase Supplier Invoice",
			filters={
				"parent": source_name,
				"parenttype": "Consolidated Purchase Order",
				"parentfield": "supplier_invoices",
				"supplier": supplier_name,
				"invoice_pdf": ["is", "set"],
			},
			fields=["invoice_document", "invoice_pdf"],
			order_by="idx asc",
		)
		seen_urls = set()
		files = []
		for row in rows:
			if row.invoice_pdf in seen_urls:
				continue
			seen_urls.add(row.invoice_pdf)
			files.append(
				{
					"file_name": row.invoice_document
					or ConsolidatedPurchaseOrder._get_supplier_invoice_file_name(row.invoice_pdf),
					"file_url": row.invoice_pdf,
				}
			)
		result.append(
			{
				"consolidated_order": source_name,
				"supplier": supplier_name,
				"files": files,
			}
		)
	if include_purchase_invoices:
		return {"groups": result, "purchase_invoices": sorted(purchase_invoice_names)}
	return result


@frappe.whitelist()
def get_delivery_notes_for_purchase_order(purchase_order: str):
	order = frappe.get_doc("Purchase Order", purchase_order)
	order.check_permission("read")
	if not order.get("custom_consolidated_purchase_order") or not order.supplier:
		return []
	return frappe.get_all(
		"Consolidated Purchase Delivery Note",
		filters={
			"parent": order.custom_consolidated_purchase_order,
			"parenttype": "Consolidated Purchase Order",
			"parentfield": "delivery_notes",
			"supplier": order.supplier,
		},
		fields=["delivery_note_document", "delivery_note_file"],
		order_by="idx asc",
	)


@frappe.whitelist()
def get_purchase_invoice_options(source_name: str):
	doc = frappe.get_doc("Consolidated Purchase Order", source_name)
	doc.check_permission("read")
	orders = frappe.get_all(
		"Purchase Order",
		filters={
			"custom_consolidated_purchase_order": source_name,
			"docstatus": 1,
			"status": ["not in", ["Closed", "Cancelled"]],
			"per_billed": ["<", 100],
		},
		fields=["name", "supplier", "supplier_name", "grand_total", "currency", "per_billed"],
		order_by="supplier_name asc, name asc",
	)
	invoice_suppliers = _get_supplier_invoice_suppliers(source_name)
	missing_suppliers = []
	for order in orders:
		if order.supplier not in invoice_suppliers and not any(
			row["supplier"] == order.supplier for row in missing_suppliers
		):
			missing_suppliers.append(
				{
					"supplier": order.supplier,
					"supplier_name": order.supplier_name or order.supplier,
				}
			)

	return {
		"eligible_orders": [order for order in orders if order.supplier in invoice_suppliers],
		"missing_suppliers": missing_suppliers,
	}


def _get_supplier_invoice_suppliers(source_name):
	return set(
		frappe.get_all(
			"Consolidated Purchase Supplier Invoice",
			filters={
				"parent": source_name,
				"parenttype": "Consolidated Purchase Order",
				"parentfield": "supplier_invoices",
				"invoice_pdf": ["is", "set"],
			},
			pluck="supplier",
		)
	)


@frappe.whitelist()
def get_purchase_order_summary(source_name: str):
	doc = frappe.get_doc("Consolidated Purchase Order", source_name)
	doc.check_permission("read")
	return _get_purchase_order_summary(source_name)


@frappe.whitelist()
def get_approval_route_summary(source_name: str):
	from erpnext.buying.procurement_final_approval import (
		get_approval_threshold,
		get_department_head_approval,
		get_document_approved_users,
		get_document_final_approvers,
		has_administrator_approval,
		is_automatic_final_approval,
	)

	doc = frappe.get_doc("Consolidated Purchase Order", source_name)
	doc.check_permission("read")

	material_requests = _get_material_request_summaries(doc)

	stage_states = {
		"preparation": {"Чернетка", "Потребує доопрацювання"},
		"department_review": {"Перевірка підрозділу"},
		"final_approval": {"Фінальне погодження"},
		"posting": {"Погоджено"},
	}
	stage_actors = {}
	workflow_actions = frappe.get_all(
		"Workflow Action",
		filters={
			"reference_doctype": "Consolidated Purchase Order",
			"reference_name": source_name,
			"status": "Completed",
			"completed_by": ["is", "set"],
		},
		fields=["workflow_state", "completed_by", "modified"],
		order_by="modified asc",
	)
	for action in workflow_actions:
		for stage, states in stage_states.items():
			if action.workflow_state in states:
				stage_actors[stage] = _get_user_summary(action.completed_by)

	current_assignees = frappe.get_all(
		"ToDo",
		filters={
			"reference_type": "Consolidated Purchase Order",
			"reference_name": source_name,
			"status": "Open",
		},
		pluck="allocated_to",
		order_by="creation asc",
	)
	current_assignees = [_get_user_summary(user) for user in dict.fromkeys(current_assignees) if user]
	final_approved_users = [_get_user_summary(user) for user in get_document_approved_users(doc)]
	external_payer = (
		material_requests[0].created_by if doc.items_already_purchased and material_requests else None
	)

	return {
		"material_requests": material_requests,
		"stage_actors": stage_actors,
		"current_assignees": current_assignees,
		"final_approval_count": cint(doc.final_approval_count),
		"final_approval_required": len(get_document_final_approvers(doc)),
		"final_approved_users": final_approved_users,
		"final_approvers": [_get_user_summary(user) for user in get_document_final_approvers(doc)],
		"final_approval_automatic": is_automatic_final_approval(doc),
		"final_approval_administrator": has_administrator_approval(doc),
		"final_approval_department_head": get_department_head_approval(doc),
		"final_approval_threshold": doc.ceo_approval_threshold or get_approval_threshold(),
		"external_payment": bool(doc.items_already_purchased),
		"external_payer": external_payer,
		**_get_invoice_receipt_summary(source_name),
	}


def _get_material_request_summaries(doc):
	material_request_names = sorted(
		{row.material_request for row in doc.items if row.material_request}
		or ({doc.material_request} if doc.material_request else set())
	)
	return _get_material_request_summaries_by_names(material_request_names)


@frappe.whitelist()
def get_material_request_summaries(material_requests: str | list[str]):
	material_request_names = sorted(set(frappe.parse_json(material_requests) or []))
	for name in material_request_names:
		frappe.get_doc("Material Request", name).check_permission("read")
	return _get_material_request_summaries_by_names(material_request_names)


def _get_material_request_summaries_by_names(material_request_names):
	if not material_request_names:
		return []

	material_requests = frappe.get_all(
		"Material Request",
		filters={"name": ["in", material_request_names]},
		fields=["name", "owner", "custom_procurement_comment"],
		order_by="creation asc",
	)
	for request in material_requests:
		request.created_by = _get_user_summary(request.owner)
		comment = request.custom_procurement_comment or ""
		request.procurement_comment = sanitize_html(comment) if strip_html(comment).strip() else None
		request.pop("custom_procurement_comment", None)
	return material_requests


def sync_consolidated_purchase_order_progress(source_name, *, notify=True):
	if not source_name or not frappe.db.exists("Consolidated Purchase Order", source_name):
		return

	rows = _get_purchase_order_summary(source_name)
	total = sum(flt(row.grand_total) for row in rows)
	billed = sum(flt(row.grand_total) * flt(row.per_billed) / 100 for row in rows)
	paid = sum(flt(row.paid_amount) for row in rows)
	receipt_summary = _get_invoice_receipt_summary(source_name)
	frappe.db.set_value(
		"Consolidated Purchase Order",
		source_name,
		{
			"per_billed": _as_percent(billed, total),
			"per_paid": _as_percent(paid, total),
			"payment_invoice_count": receipt_summary["payment_invoice_count"],
			"payment_receipt_count": receipt_summary["payment_receipt_count"],
			"payment_receipts_progress": receipt_summary["payment_receipts_progress"],
		},
		update_modified=False,
	)

	from erpnext.buying.procurement_automation import sync_procurement_completion_status

	sync_procurement_completion_status(source_name, receipt_summary, notify=notify)


def sync_linked_consolidated_purchase_order_progress(doc, method=None):
	source_names = set()
	if doc.doctype in ("Purchase Order", "Purchase Invoice"):
		if doc.get("custom_consolidated_purchase_order"):
			source_names.add(doc.custom_consolidated_purchase_order)
	elif doc.doctype == "Purchase Receipt":
		purchase_orders = {row.purchase_order for row in (doc.get("items") or []) if row.purchase_order}
		if purchase_orders:
			source_names.update(
				frappe.get_all(
					"Purchase Order",
					filters={"name": ["in", list(purchase_orders)]},
					pluck="custom_consolidated_purchase_order",
				)
			)
	elif doc.doctype == "Payment Entry":
		for reference in doc.get("references") or []:
			if reference.reference_doctype not in ("Purchase Order", "Purchase Invoice"):
				continue
			source_name = frappe.db.get_value(
				reference.reference_doctype,
				reference.reference_name,
				"custom_consolidated_purchase_order",
			)
			if source_name:
				source_names.add(source_name)

	for source_name in (name for name in source_names if name):
		sync_consolidated_purchase_order_progress(source_name)
		if doc.doctype == "Purchase Receipt" and method == "on_submit":
			from erpnext.buying.procurement_automation import notify_procurement_receipt

			notify_procurement_receipt(source_name, doc.name)


def sync_all_consolidated_purchase_order_progress():
	if not frappe.db.table_exists("Consolidated Purchase Order"):
		return
	for source_name in frappe.get_all("Consolidated Purchase Order", pluck="name"):
		sync_consolidated_purchase_order_progress(source_name, notify=False)


def _get_purchase_order_summary(source_name):
	orders = frappe.get_all(
		"Purchase Order",
		filters={
			"custom_consolidated_purchase_order": source_name,
			"docstatus": 1,
		},
		fields=[
			"name",
			"supplier",
			"supplier_name",
			"grand_total",
			"currency",
			"per_billed",
			"per_received",
			"advance_paid",
		],
		order_by="supplier_name asc, name asc",
	)
	paid_by_order = _get_paid_amounts_by_purchase_order(source_name, orders)
	receipt_summary = _get_invoice_receipt_summary(source_name, orders)
	for order in orders:
		order.paid_amount = min(
			flt(order.grand_total),
			max(flt(order.advance_paid), flt(paid_by_order.get(order.name))),
		)
		order.per_paid = _as_percent(order.paid_amount, order.grand_total)
		order_summary = receipt_summary["by_order"].get(order.name, {})
		order.payment_complete = order_summary.get("payment_complete", False)
		order.fiscal_receipt_added = order_summary.get("fiscal_receipt_added", False)
		order.purchase_receipts = order_summary.get("purchase_receipts", [])
		order.purchase_receipt_complete = order_summary.get("purchase_receipt_complete", False)
	return orders


def _get_paid_amounts_by_purchase_order(source_name, orders):
	paid_by_order = defaultdict(float)
	invoices = frappe.get_all(
		"Purchase Invoice",
		filters={"custom_consolidated_purchase_order": source_name, "docstatus": 1},
		fields=["name", "supplier", "grand_total", "outstanding_amount"],
	)
	if not invoices:
		return paid_by_order

	invoice_names = [invoice.name for invoice in invoices]
	invoice_items = frappe.get_all(
		"Purchase Invoice Item",
		filters={"parent": ["in", invoice_names], "purchase_order": ["is", "set"]},
		fields=["parent", "purchase_order", "base_net_amount"],
	)
	weights_by_invoice = defaultdict(lambda: defaultdict(float))
	for row in invoice_items:
		weights_by_invoice[row.parent][row.purchase_order] += abs(flt(row.base_net_amount))

	orders_by_supplier = defaultdict(list)
	for order in orders:
		orders_by_supplier[order.supplier].append(order.name)

	for invoice in invoices:
		paid_amount = max(0, flt(invoice.grand_total) - flt(invoice.outstanding_amount))
		weights = weights_by_invoice.get(invoice.name)
		if weights:
			total_weight = sum(weights.values())
			if total_weight:
				for purchase_order, weight in weights.items():
					paid_by_order[purchase_order] += paid_amount * weight / total_weight
				continue

		matching_orders = orders_by_supplier.get(invoice.supplier) or []
		if len(matching_orders) == 1:
			paid_by_order[matching_orders[0]] += paid_amount

	return paid_by_order


def _get_invoice_receipt_summary(source_name, orders=None):
	"""Summarize verified payments and submitted Purchase Receipts for every order."""
	external_payment = bool(
		frappe.db.get_value("Consolidated Purchase Order", source_name, "items_already_purchased")
	)
	invoices = frappe.get_all(
		"Purchase Invoice",
		filters={"custom_consolidated_purchase_order": source_name, "docstatus": 1},
		fields=["name", "supplier", "grand_total", "outstanding_amount"],
	)
	invoice_names = [invoice.name for invoice in invoices]
	payment_references = (
		frappe.get_all(
			"Payment Entry Reference",
			filters={
				"reference_doctype": "Purchase Invoice",
				"reference_name": ["in", invoice_names],
				"parenttype": "Payment Entry",
				"docstatus": 1,
			},
			fields=["parent", "reference_name"],
		)
		if invoice_names
		else []
	)
	payment_entries = set(reference.parent for reference in payment_references)
	receipt_entries = (
		frappe.get_all(
			"Payment Entry",
			filters={
				"name": ["in", list(payment_entries)],
				"docstatus": 1,
				"custom_fiscal_receipt": ["is", "set"],
			},
			fields=["name", "modified_by", "modified"],
			order_by="modified asc",
		)
		if payment_entries
		else []
	)
	receipt_entry_names = {entry.name for entry in receipt_entries}
	orders = orders or frappe.get_all(
		"Purchase Order",
		filters={"custom_consolidated_purchase_order": source_name, "docstatus": 1},
		fields=["name", "supplier", "supplier_name", "per_billed", "per_received"],
	)
	purchase_receipts_by_order, receipt_actors = _get_purchase_receipts_by_order(orders)
	delivery_note_suppliers = set(
		frappe.get_all(
			"Consolidated Purchase Delivery Note",
			filters={
				"parent": source_name,
				"parenttype": "Consolidated Purchase Order",
				"parentfield": "delivery_notes",
				"delivery_note_file": ["is", "set"],
			},
			pluck="supplier",
		)
	)
	invoice_orders = _get_invoice_purchase_orders(invoices, orders)
	invoices_by_order = defaultdict(list)
	for invoice in invoices:
		for purchase_order in invoice_orders.get(invoice.name, set()):
			invoices_by_order[purchase_order].append(invoice)

	payment_entries_by_invoice = defaultdict(set)
	for reference in payment_references:
		payment_entries_by_invoice[reference.reference_name].add(reference.parent)

	by_order = {}
	created_invoice_count = 0
	payment_complete_count = 0
	completed_supplier_count = 0
	for order in orders:
		order_invoices = invoices_by_order.get(order.name, [])
		if order_invoices:
			created_invoice_count += 1
		payment_complete = external_payment or (
			bool(order_invoices)
			and flt(order.per_billed) >= 99.99
			and all(abs(flt(invoice.outstanding_amount)) <= 0.01 for invoice in order_invoices)
		)
		order_payment_entries = {
			payment_entry
			for invoice in order_invoices
			for payment_entry in payment_entries_by_invoice.get(invoice.name, set())
		}
		fiscal_receipt_added = external_payment or bool(order_payment_entries & receipt_entry_names)
		fully_completed = payment_complete and fiscal_receipt_added
		purchase_receipts = purchase_receipts_by_order.get(order.name, [])
		delivery_note_attached = order.supplier in delivery_note_suppliers
		warehouse_receipt_complete = bool(purchase_receipts) and flt(order.per_received) >= 99.99
		purchase_receipt_complete = warehouse_receipt_complete and delivery_note_attached
		if payment_complete:
			payment_complete_count += 1
		if fully_completed:
			completed_supplier_count += 1
		by_order[order.name] = {
			"invoice_count": len(order_invoices),
			"payment_complete": payment_complete,
			"fiscal_receipt_added": fiscal_receipt_added,
			"fully_completed": fully_completed,
			"purchase_receipts": purchase_receipts,
			"warehouse_receipt_complete": warehouse_receipt_complete,
			"delivery_note_attached": delivery_note_attached,
			"purchase_receipt_complete": purchase_receipt_complete,
		}

	supplier_count = len(orders)
	users = list(dict.fromkeys(entry.modified_by for entry in receipt_entries if entry.modified_by))
	purchase_receipt_complete = _is_purchase_receipt_stage_complete(external_payment, orders, by_order)
	return {
		"submitted_invoice_count": len(invoices),
		"created_invoice_count": created_invoice_count,
		"payment_invoice_count": supplier_count,
		"payment_complete_count": payment_complete_count,
		"payment_receipt_count": completed_supplier_count,
		"payment_receipts_progress": _format_receipt_progress(completed_supplier_count, supplier_count),
		"payment_actors": [_get_user_summary(user) for user in users],
		"warehouse_receipt_complete": bool(orders)
		and all(row["warehouse_receipt_complete"] for row in by_order.values()),
		"purchase_receipt_complete": purchase_receipt_complete,
		"missing_delivery_note_suppliers": list(
			dict.fromkeys(
				(order.supplier_name or order.supplier)
				for order in orders
				if order.supplier not in delivery_note_suppliers
			)
		),
		"receipt_actors": [_get_user_summary(user) for user in receipt_actors],
		"by_order": by_order,
	}


def _is_purchase_receipt_stage_complete(external_payment, orders, by_order):
	"""The warehouse completes receipt only by submitting receipts for every order."""
	return bool(orders) and all(row["purchase_receipt_complete"] for row in by_order.values())


def _get_purchase_receipts_by_order(orders):
	order_names = [order.name for order in orders]
	if not order_names:
		return {}, []

	items = frappe.get_all(
		"Purchase Receipt Item",
		filters={"purchase_order": ["in", order_names], "docstatus": ["<", 2]},
		fields=["parent", "purchase_order", "warehouse"],
	)
	receipt_names = list(dict.fromkeys(row.parent for row in items))
	if not receipt_names:
		return {}, []

	receipts = frappe.get_all(
		"Purchase Receipt",
		filters={"name": ["in", receipt_names], "docstatus": ["<", 2]},
		fields=["name", "status", "docstatus", "modified_by", "modified"],
		order_by="posting_date asc, creation asc",
	)
	receipts_by_name = {receipt.name: receipt for receipt in receipts}
	by_order = defaultdict(list)
	for item in items:
		receipt = receipts_by_name.get(item.parent)
		if not receipt:
			continue
		if not any(
			row["name"] == receipt.name and row["warehouse"] == item.warehouse
			for row in by_order[item.purchase_order]
		):
			by_order[item.purchase_order].append(
				{
					"name": receipt.name,
					"status": receipt.status,
					"docstatus": receipt.docstatus,
					"warehouse": item.warehouse,
					"purchase_order": item.purchase_order,
				}
			)
	actors = list(
		dict.fromkeys(
			receipt.modified_by for receipt in receipts if receipt.docstatus == 1 and receipt.modified_by
		)
	)
	return dict(by_order), actors


def _get_invoice_purchase_orders(invoices, orders):
	invoice_names = [invoice.name for invoice in invoices]
	invoice_orders = defaultdict(set)
	if invoice_names:
		for row in frappe.get_all(
			"Purchase Invoice Item",
			filters={"parent": ["in", invoice_names], "purchase_order": ["is", "set"]},
			fields=["parent", "purchase_order"],
		):
			invoice_orders[row.parent].add(row.purchase_order)

	orders_by_supplier = defaultdict(list)
	for order in orders:
		orders_by_supplier[order.supplier].append(order.name)
	for invoice in invoices:
		if invoice_orders.get(invoice.name):
			continue
		matching_orders = orders_by_supplier.get(invoice.supplier) or []
		if len(matching_orders) == 1:
			invoice_orders[invoice.name].add(matching_orders[0])
	return invoice_orders


def _format_receipt_progress(receipt_count, invoice_count):
	return f"{receipt_count}/{invoice_count}"


def _get_user_summary(user):
	return {
		"user": user,
		"full_name": frappe.get_cached_value("User", user, "full_name") or user,
	}


def _as_percent(amount, total):
	if not flt(total):
		return 0
	return min(100, max(0, flt(amount) / flt(total) * 100))


@frappe.whitelist()
def make_purchase_invoice(source_name: str, supplier: str | None = None):
	supplier = supplier or (frappe.flags.args or {}).get("supplier")
	if not supplier:
		frappe.throw(_("Supplier is required for all selected Items"))

	doc = frappe.get_doc("Consolidated Purchase Order", source_name)
	doc.check_permission("read")
	if doc.docstatus != 1:
		frappe.throw(_("Submit the consolidated order before creating a Purchase Invoice."))
	if supplier not in _get_supplier_invoice_suppliers(source_name):
		frappe.throw(
			_("Attach at least one supplier invoice for {0} before creating a Purchase Invoice.").format(
				frappe.bold(supplier)
			),
			title=_("Supplier invoice required"),
		)

	purchase_order = frappe.db.get_value(
		"Purchase Order",
		{
			"custom_consolidated_purchase_order": source_name,
			"supplier": supplier,
			"docstatus": 1,
			"status": ["not in", ["Closed", "Cancelled"]],
			"per_billed": ["<", 100],
		},
		"name",
	)
	if not purchase_order:
		frappe.throw(_("No billable Purchase Order was found for supplier {0}.").format(supplier))

	from erpnext.buying.doctype.purchase_order.purchase_order import get_mapped_purchase_invoice

	invoice = get_mapped_purchase_invoice(purchase_order)
	invoice.custom_consolidated_purchase_order = source_name
	if doc.items_already_purchased:
		from erpnext.buying.procurement_automation import set_external_payment_details

		invoice.is_paid = 1
		set_external_payment_details(invoice, doc)
	return invoice
