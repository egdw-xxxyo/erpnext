import re

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt
from pypika.functions import Coalesce
from pypika.terms import Criterion, CustomFunction

from erpnext.buying.doctype.consolidated_purchase_order.delivery import (
	CPO,
	DELIVERY_METHODS,
	normalize_recipient_phone,
	normalize_waybill,
	recipient_phone_key,
	validate_waybill,
)

PURCHASE_RECEIPT = "Purchase Receipt"
PURCHASE_ORDER = "Purchase Order"
UNRECEIVABLE_STATUSES = ("Closed", "On Hold", "Completed")
MAX_MATCHES = 25
Replace = CustomFunction("REPLACE", ["value", "old", "new"])


def validate_parcel(doc, method=None):
	if not cint(doc.get("custom_is_parcel")):
		for field in (
			"custom_parcel_carrier",
			"custom_parcel_tracking_number",
			"custom_parcel_recipient_phone",
			"custom_parcel_recipient_name",
		):
			if doc.get(field):
				doc.set(field, None)
		return

	if not DELIVERY_METHODS.get(doc.custom_parcel_carrier, {}).get("pattern"):
		frappe.throw(_("Select a postal carrier."))
	doc.custom_parcel_tracking_number = validate_waybill(
		doc.custom_parcel_carrier, doc.custom_parcel_tracking_number
	)
	doc.custom_parcel_recipient_phone = normalize_recipient_phone(doc.custom_parcel_recipient_phone)
	doc.custom_parcel_recipient_name = cstr(doc.custom_parcel_recipient_name).strip() or None


def _name_key(value):
	return " ".join(cstr(value).casefold().split())


@frappe.whitelist(methods=["POST"])
def find_parcel_orders(
	delivery_type: str = "",
	tracking_number: str = "",
	recipient_phone: str | None = None,
	recipient_name: str | None = None,
	item_codes: str | list[str] | None = None,
	supplier: str | None = None,
):
	frappe.has_permission(PURCHASE_RECEIPT, "read", throw=True)
	if not frappe.has_permission(CPO, "read") or not frappe.has_permission(PURCHASE_ORDER, "read"):
		return []

	phone = recipient_phone_key(recipient_phone)
	tracking_matches = _tracking_matches(delivery_type, tracking_number, phone, recipient_name)
	recipient_phone_matches, initiator_phone_matches = _phone_matches(phone)
	parcel_matches = tracking_matches.keys() | recipient_phone_matches | initiator_phone_matches
	open_matches = _open_order_matches(set(frappe.parse_json(item_codes) or []), supplier, parcel_matches)
	if not open_matches:
		return []

	visible_orders = frappe.get_list(
		CPO,
		filters={"name": ["in", sorted(open_matches)], "docstatus": 1},
		pluck="name",
		order_by="creation desc, name desc",
		limit_page_length=0,
	)
	results = []
	for order_name in sorted(
		visible_orders,
		key=lambda name: (
			name in tracking_matches,
			tracking_matches.get(name, (False, False)),
			name in recipient_phone_matches,
			name in initiator_phone_matches,
			*open_matches[name],
		),
		reverse=True,
	):
		order = frappe.get_doc(CPO, order_name)
		if not order.has_permission("read"):
			continue
		order.apply_fieldlevel_read_permissions()
		item_count, supplier_match = open_matches[order_name]
		results.append(
			{
				"name": order.name,
				"company": order.company,
				"lead_buyer": _full_name(order.get("initiator_user") or order.owner),
				"initiator": _full_name(order.get("request_initiator_user")),
				"waybill_match": order_name in tracking_matches,
				"recipient_phone_match": order_name in recipient_phone_matches,
				"initiator_phone_match": order_name in initiator_phone_matches,
				"recipient_name_match": tracking_matches.get(order_name, (False, False))[1],
				"item_match": bool(item_count),
				"supplier_match": bool(supplier_match),
				"items": [
					{field: item.get(field) for field in ("item_code", "item_name", "qty", "uom")}
					for item in order.get("items") or []
				],
			}
		)
		if len(results) == MAX_MATCHES:
			break
	return results


def _tracking_matches(delivery_type, tracking_number, phone, recipient_name):
	pattern = DELIVERY_METHODS.get(delivery_type, {}).get("pattern")
	tracking_number = normalize_waybill(tracking_number)
	if not pattern or not re.fullmatch(pattern, tracking_number):
		return {}

	name = _name_key(recipient_name)
	score_by_order = {}
	for row in frappe.get_all(
		"Consolidated Purchase Shipment",
		filters={
			"parenttype": CPO,
			"parentfield": "shipments",
			"delivery_type": delivery_type,
			"tracking_number": tracking_number,
		},
		fields=["parent", "recipient_phone", "recipient_name"],
	):
		match = (
			bool(phone and phone == recipient_phone_key(row.recipient_phone)),
			bool(name and name == _name_key(row.recipient_name)),
		)
		score_by_order[row.parent] = max(match, score_by_order.get(row.parent, (False, False)))
	return score_by_order


def _phone_matches(phone):
	if not phone:
		return set(), set()

	shipment = frappe.qb.DocType("Consolidated Purchase Shipment")
	consolidated = frappe.qb.DocType(CPO)
	user = frappe.qb.DocType("User")
	recipient_matches = (
		frappe.qb.from_(shipment)
		.select(shipment.parent)
		.where(shipment.parenttype == CPO)
		.where(shipment.parentfield == "shipments")
		.where(_phone_matches_field(shipment.recipient_phone, phone))
		.distinct()
		.run(pluck=True)
	)
	initiator_matches = (
		frappe.qb.from_(consolidated)
		.inner_join(user)
		.on(user.name == consolidated.request_initiator_user)
		.select(consolidated.name)
		.where(consolidated.docstatus == 1)
		.where(_phone_matches_field(user.mobile_no, phone) | _phone_matches_field(user.phone, phone))
		.run(pluck=True)
	)
	return set(recipient_matches), set(initiator_matches)


def _phone_matches_field(field, phone):
	# Match both the canonical mask and numbers saved before the mask was introduced.
	for char in (" ", "\u00a0", "\u202f", "\t", "(", ")", "-", "."):
		field = Replace(field, char, "")
	return field.isin((phone, f"38{phone}", f"+38{phone}", f"0038{phone}"))


def _open_order_matches(item_codes, supplier, parcel_matches):
	filters = []
	purchase_line = frappe.qb.DocType("Purchase Order Item")
	purchase_order = frappe.qb.DocType(PURCHASE_ORDER)
	if parcel_matches:
		filters.append(purchase_order.custom_consolidated_purchase_order.isin(sorted(parcel_matches)))
	if item_codes:
		filters.append(purchase_line.item_code.isin(sorted(item_codes)))
	if supplier:
		filters.append(purchase_order.supplier == supplier)
	if not filters:
		return {}

	rows = (
		frappe.qb.from_(purchase_order)
		.inner_join(purchase_line)
		.on(purchase_line.parent == purchase_order.name)
		.select(
			purchase_order.name,
			purchase_order.custom_consolidated_purchase_order.as_("consolidated_order"),
			purchase_line.item_code,
			purchase_order.supplier,
		)
		.where(purchase_order.custom_consolidated_purchase_order != "")
		.where(purchase_order.docstatus == 1)
		.where(purchase_order.status.notin(UNRECEIVABLE_STATUSES))
		.where(Coalesce(purchase_line.delivered_by_supplier, 0) == 0)
		.where(purchase_line.qty > Coalesce(purchase_line.received_qty, 0))
		.where(Criterion.any(filters))
		.distinct()
		.run(as_dict=True)
	)
	if not rows:
		return {}
	visible = set(
		frappe.get_list(
			PURCHASE_ORDER,
			filters={"name": ["in", sorted({row.name for row in rows})]},
			pluck="name",
			limit_page_length=0,
		)
	)
	matches = {}
	for row in rows:
		if row.name not in visible:
			continue
		matched_items, matched_supplier = matches.setdefault(row.consolidated_order, (set(), False))
		if row.item_code in item_codes:
			matched_items.add(row.item_code)
		matches[row.consolidated_order] = (
			matched_items,
			matched_supplier or bool(supplier and row.supplier == supplier),
		)
	return {parent: (len(items), supplier_match) for parent, (items, supplier_match) in matches.items()}


@frappe.whitelist()
def get_parcel_purchase_orders(consolidated_order: str):
	frappe.has_permission(PURCHASE_RECEIPT, "read", throw=True)
	consolidated = _get_consolidated_order(consolidated_order)
	orders = []
	if consolidated.docstatus != 1 or not frappe.has_permission(PURCHASE_ORDER, "read"):
		return orders
	names = frappe.get_list(
		PURCHASE_ORDER,
		filters={"custom_consolidated_purchase_order": consolidated_order, "docstatus": 1},
		pluck="name",
		limit_page_length=0,
	)
	for name in names:
		order = frappe.get_doc(PURCHASE_ORDER, name)
		if not order.has_permission("read") or order.status in UNRECEIVABLE_STATUSES:
			continue
		items = list(_receivable_rows(order).values())
		if items:
			orders.append(
				{"name": name, "supplier": order.supplier, "company": order.company, "items": items}
			)
	return orders


def _get_consolidated_order(name):
	order = frappe.get_doc(CPO, name)
	order.check_permission("read")
	return order


def _receivable_rows(order):
	return {
		row.name: {
			"name": row.name,
			"item_code": row.item_code,
			"item_name": row.item_name,
			"uom": row.uom,
			"remaining": flt(flt(row.qty) - flt(row.received_qty), row.precision("qty")),
		}
		for row in order.items
		if not row.delivered_by_supplier and flt(row.qty) > flt(row.received_qty)
	}


@frappe.whitelist(methods=["POST"])
def link_parcel_purchase_order(
	consolidated_order: str,
	purchase_order: str,
	receipt: str | dict,
	quantities: str | dict[str, float],
):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	if _get_consolidated_order(consolidated_order).docstatus != 1:
		frappe.throw(_("This consolidated order is no longer available for receipt."))
	order = frappe.get_doc(PURCHASE_ORDER, purchase_order)
	order.check_permission("read")
	if (
		order.custom_consolidated_purchase_order != consolidated_order
		or order.docstatus != 1
		or order.status in UNRECEIVABLE_STATUSES
	):
		frappe.throw(_("Select an open purchase order from this consolidated order."))
	receipt = frappe.parse_json(receipt)
	if receipt.get("doctype") != PURCHASE_RECEIPT:
		frappe.throw(_("Select a draft Purchase Receipt."))
	doc = frappe.get_doc(receipt)
	if doc.is_new():
		doc.check_permission("create")
	else:
		saved = frappe.get_doc(PURCHASE_RECEIPT, doc.name)
		saved.check_permission("write")
		_check_manual_receipt(saved)
	_check_manual_receipt(doc)

	available = _receivable_rows(order)
	quantities = {key: flt(qty) for key, qty in frappe.parse_json(quantities).items() if flt(qty)}
	if not quantities or any(
		key not in available or not 0 < qty <= available[key]["remaining"] for key, qty in quantities.items()
	):
		frappe.throw(_("Enter a received quantity within the outstanding quantity of the selected items."))
	manual = [row for row in doc.items if row.item_code]
	if manual and doc.company != order.company:
		frappe.throw(_("Set the receipt company to the purchase order company before linking entered items."))

	doc.set("items", [])
	make_purchase_receipt(order.name, doc, args={"filtered_children": list(quantities)})
	mapped = {row.purchase_order_item: row for row in doc.items}
	if mapped.keys() != quantities.keys():
		frappe.throw(_("The outstanding items changed. Reopen the purchase order and try again."))
	doc.set("items", manual)
	_link_manual_items(manual, mapped, quantities)
	for source, qty in quantities.items():
		if qty > 0:
			row = mapped[source]
			row.idx = 0
			row.qty = qty
			row.received_qty = qty
			doc.append("items", row)
	doc.run_method("calculate_taxes_and_totals")
	return doc


def _check_manual_receipt(doc):
	if (
		doc.docstatus
		or doc.is_return
		or doc.amended_from
		or doc.subcontracting_receipt
		or doc.inter_company_reference
		or any(
			row.purchase_order
			or row.purchase_order_item
			or row.purchase_invoice
			or row.purchase_invoice_item
			or row.material_request
			or row.material_request_item
			for row in doc.get("items", [])
		)
	):
		frappe.throw(_("Select a draft Purchase Receipt without a source document."))


def _link_manual_items(manual, mapped, quantities):
	fields = (
		"purchase_order",
		"purchase_order_item",
		"material_request",
		"material_request_item",
		"project",
		"rate",
	)
	for row in manual:
		same_item = [source for source, item in mapped.items() if item.item_code == row.item_code]
		if not same_item:
			continue
		candidates = [source for source in same_item if mapped[source].uom == row.uom]
		if not candidates:
			frappe.throw(_("Row {0}: Use the unit of measure from the purchase order item.").format(row.idx))
		qty = flt(row.qty) + flt(row.rejected_qty)
		source = next((name for name in candidates if 0 < qty <= quantities[name]), None)
		if not source:
			frappe.throw(
				_("Row {0}: Select enough quantity from one matching purchase order item.").format(row.idx)
			)
		row.update({field: mapped[source].get(field) for field in fields})
		quantities[source] = flt(quantities[source] - qty, row.precision("qty"))


def _full_name(user):
	return (frappe.get_cached_value("User", user, "full_name") or user) if user else None
