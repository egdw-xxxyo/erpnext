"""Carry the buyer's justification and its authors through procurement."""

import json

import frappe
from frappe import _
from frappe.utils import cstr

FIELD = "custom_order_justification"
AUTHORS = "custom_order_justification_authors"
INHERITED = "custom_order_justification_inherited"
SECTION = "custom_order_justification_section"
MIN_LENGTH = 10
PLACEMENT = {
	"Material Request": "items",
	"Consolidated Purchase Order": "initiator_user",
	"Purchase Invoice": "custom_payment_route_snapshot",
	"Payment Request": "custom_payment_route_snapshot",
}


def setup():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields({doctype: _layout_fields(doctype, anchor) for doctype, anchor in PLACEMENT.items()})
	_arrange_material_request_justification()


def _layout_fields(doctype, anchor):
	fields = []
	if doctype != "Material Request":
		fields.append({"fieldname": SECTION, "fieldtype": "Section Break", "insert_after": anchor})
		anchor = SECTION
	return [
		*fields,
		{
			"fieldname": FIELD,
			"fieldtype": "Small Text",
			"label": "Order Justification",
			"insert_after": anchor,
		},
		{
			"fieldname": AUTHORS,
			"fieldtype": "Small Text",
			"label": "Order Justification Authors",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
			"insert_after": FIELD,
		},
		{
			"fieldname": INHERITED,
			"fieldtype": "Check",
			"label": "Inherited Order Justification",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
			"insert_after": AUTHORS,
		},
	]


def _arrange_material_request_justification():
	doctype = "Material Request"
	comment_field = "custom_procurement_comment"
	comment = f"{doctype}-{comment_field}"
	if (anchor := frappe.db.get_value("Custom Field", comment, "insert_after")) and anchor != INHERITED:
		frappe.db.set_value("Custom Field", comment, "insert_after", INHERITED, update_modified=False)
		frappe.clear_cache(doctype=doctype)

	if section := frappe.db.exists(
		"Custom Field", {"dt": doctype, "fieldname": SECTION, "fieldtype": "Section Break"}
	):
		frappe.delete_doc("Custom Field", section, ignore_permissions=True)

	if frappe.get_meta(doctype).get("field_order"):
		from erpnext.patches.setup_custom_fields import _arrange_field_order

		_arrange_field_order(
			doctype,
			((FIELD, "items"), (AUTHORS, FIELD), (INHERITED, AUTHORS), (comment_field, INHERITED)),
		)


def _applies(doc):
	if doc.doctype == "Material Request":
		return doc.material_request_type == "Purchase"
	if doc.doctype == "Payment Request":
		return doc.reference_doctype == "Purchase Invoice" or doc.payment_request_type == "Outward"
	return True


def _sources(doc):
	if doc.doctype == "Payment Request":
		return (
			{("Purchase Invoice", doc.reference_name)}
			if doc.reference_doctype == "Purchase Invoice" and doc.reference_name
			else set()
		)
	if doc.doctype not in {"Consolidated Purchase Order", "Purchase Invoice"}:
		return set()

	items = doc.get("items") or []
	requests = {
		("Material Request", row.get("material_request")) for row in items if row.get("material_request")
	}
	if doc.doctype == "Consolidated Purchase Order":
		return requests or (
			{("Material Request", doc.material_request)} if doc.get("material_request") else set()
		)
	if doc.get("is_return") and doc.get("return_against"):
		return {("Purchase Invoice", doc.return_against)}
	if doc.get("custom_consolidated_purchase_order"):
		return {("Consolidated Purchase Order", doc.custom_consolidated_purchase_order)}
	orders = {row.get("purchase_order") for row in items if row.get("purchase_order")}
	if orders and frappe.get_meta("Purchase Order").has_field("custom_consolidated_purchase_order"):
		consolidated = frappe.get_all(
			"Purchase Order",
			filters={"name": ["in", sorted(orders)], "company": doc.company},
			pluck="custom_consolidated_purchase_order",
		)
		if any(consolidated):
			return {("Consolidated Purchase Order", name) for name in consolidated if name}
	return requests


def _inherited_values(doc, references):
	texts = {}
	authors = {}
	for doctype, name in sorted(references):
		source = frappe.get_doc(doctype, name)
		if source.company != doc.company or not source.get(FIELD):
			continue
		source.check_permission("read")
		texts[source.get(FIELD)] = None
		authors.update(frappe.parse_json(source.get(AUTHORS) or "{}"))
	if texts:
		return {FIELD: "\n\n".join(texts), AUTHORS: json.dumps(authors, ensure_ascii=False), INHERITED: 1}
	return {}


def prefill(doc):
	if doc.meta.has_field(FIELD) and _applies(doc):
		values = _inherited_values(doc, _sources(doc))
		if values:
			doc.update(values)
		elif doc.get(INHERITED):
			doc.update({FIELD: None, AUTHORS: None, INHERITED: 0})
	return doc


def validate(doc, method=None):
	if not doc.meta.has_field(FIELD) or not _applies(doc):
		return
	before = doc.get_doc_before_save()
	references = _sources(doc)
	if before and before.get(INHERITED) and references and references == _sources(before):
		doc.update({field: before.get(field) for field in (FIELD, AUTHORS, INHERITED)})
		return
	values = _inherited_values(doc, references)
	if values:
		doc.update(values)
		return

	text = cstr(doc.get(FIELD)).strip()
	if before and before.get(INHERITED) and text == before.get(FIELD):
		text = ""
	# Historic records may not have a reason. A generated draft can be opened and completed in Desk.
	legacy_locked = (
		before
		and not before.get(FIELD)
		and (
			before.docstatus
			or before.get("workflow_state") not in (None, "", "Draft", "Чернетка", "Потребує доопрацювання")
		)
	)
	if not text and (legacy_locked or doc.flags.order_justification_generated and doc.docstatus == 0):
		doc.update({FIELD: None, AUTHORS: None, INHERITED: 0})
		return
	if len(text) < MIN_LENGTH:
		frappe.throw(_("Order justification must contain at least {0} characters.").format(MIN_LENGTH))
	current_user = frappe.session.user
	authors = (
		before.get(AUTHORS)
		if before and before.get(FIELD) == text and before.get(AUTHORS)
		else json.dumps(
			{current_user: frappe.get_cached_value("User", current_user, "full_name") or current_user},
			ensure_ascii=False,
		)
	)
	doc.update({FIELD: text, AUTHORS: authors, INHERITED: 0})


@frappe.whitelist()
def get_invoice_justification(invoice: str, company: str):
	frappe.has_permission("Payment Request", "create", throw=True)
	source = frappe.get_doc("Purchase Invoice", invoice, check_permission="read")
	return _inherited_values(frappe._dict(company=company), {(source.doctype, source.name)})
