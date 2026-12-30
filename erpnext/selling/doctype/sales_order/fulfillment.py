from collections import defaultdict

import frappe
from frappe.model import get_permitted_fields
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import flt

from erpnext.accounts.utils import get_currency_precision

RELATED_DOCUMENTS = {
	"billing": ("Sales Invoice", "sales_order"),
	"shipping": ("Delivery Note", "against_sales_order"),
}


@frappe.whitelist(methods=["GET"])
def get_production_details(order: str) -> dict:
	frappe.get_doc("Sales Order", order, check_permission="read")
	return production_progress([order], include_rows=True).get(order, {"restricted": True})


@frappe.whitelist(methods=["POST"])
def get_production_summaries(orders: list[str]) -> dict:
	if not orders or len(orders) > 100 or not frappe.has_permission("Sales Order", "read"):
		return {}
	visible = frappe.get_list(
		"Sales Order", filters={"name": ["in", orders], "docstatus": 1}, pluck="name", limit=0
	)
	return production_progress(visible)


def production_progress(orders, *, include_rows=False):
	if not orders:
		return {}
	meta = frappe.get_meta("Sales Order")
	items_field = meta.get_field("items")
	item_fields = get_permitted_fields("Sales Order Item", parenttype="Sales Order", permission_type="read")
	if (
		not items_field
		or items_field.hidden
		or items_field.permlevel not in (0, *meta.get_permlevel_access("read"))
		or not {"item_code", "stock_qty", "produced_qty"}.issubset(item_fields)
	):
		return {}
	fields = ["name", "parent", "item_code", "stock_qty"]
	fields.extend(field for field in ("item_name", "stock_uom") if include_rows and field in item_fields)
	items = frappe.get_all(
		"Sales Order Item",
		filters={"parent": ["in", orders], "parenttype": "Sales Order", "parentfield": "items"},
		fields=fields,
		order_by="parent asc, idx asc",
	)
	result = {order: {"percent": None} for order in orders}
	if include_rows:
		for data in result.values():
			data["rows"] = []
	if not items:
		return result

	work = frappe.qb.DocType("Work Order")
	produced = {
		(row.sales_order, row.sales_order_item, row.production_item): max(flt(row.qty), 0)
		for row in frappe.qb.from_(work)
		.select(
			work.sales_order,
			work.sales_order_item,
			work.production_item,
			(Coalesce(Sum(work.produced_qty), 0) - Coalesce(Sum(work.disassembled_qty), 0)).as_("qty"),
		)
		.where(
			(work.docstatus == 1)
			& work.sales_order.isin(orders)
			& work.sales_order_item.isin([item.name for item in items])
			& (
				work.production_plan_sub_assembly_item.isnull()
				| (work.production_plan_sub_assembly_item == "")
			)
		)
		.groupby(work.sales_order, work.sales_order_item, work.production_item)
		.run(as_dict=True)
	}
	item_codes = {item.item_code for item in items if item.item_code}
	templates = {
		row.name: row.variant_of
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", list(item_codes)], "variant_of": ["is", "set"]},
			fields=["name", "variant_of"],
		)
	}
	default_boms = set(
		frappe.get_all(
			"BOM",
			filters={
				"item": ["in", list(item_codes | set(templates.values()))],
				"docstatus": 1,
				"is_active": 1,
				"is_default": 1,
			},
			pluck="item",
		)
	)
	manufacturable = default_boms | {code for code, template in templates.items() if template in default_boms}
	percentages = defaultdict(list)
	for item in items:
		key = (item.parent, item.name, item.item_code)
		planned = flt(item.stock_qty)
		actual = produced.get(key)
		percent = None
		if planned > 0 and (actual is not None or item.item_code in manufacturable):
			actual = actual or 0
			percent = min(actual / planned * 100, 100)
			percentages[item.parent].append(percent)
		if include_rows:
			result[item.parent]["rows"].append(
				{
					"item": item.get("item_name") or item.item_code,
					"uom": item.get("stock_uom"),
					"planned": planned,
					"produced": actual,
					"percent": round(percent, 1) if percent is not None else None,
				}
			)
	for order, values in percentages.items():
		result[order]["percent"] = round(sum(values) / len(values), 1)
	return result


def invoice_payments(invoices):
	if not invoices or not frappe.has_permission("Payment Entry", "read"):
		return {}
	ledger = frappe.qb.DocType("Payment Ledger Entry")
	links = (
		frappe.qb.from_(ledger)
		.select(ledger.against_voucher_no, ledger.voucher_no)
		.where(
			(ledger.against_voucher_type == "Sales Invoice")
			& ledger.against_voucher_no.isin(invoices)
			& (ledger.voucher_type == "Payment Entry")
			& (ledger.delinked == 0)
		)
		.distinct()
		.run()
	)
	if not links:
		return {}
	visible = frappe.get_list(
		"Payment Entry",
		filters={
			"name": ["in", list({payment for _, payment in links})],
			"docstatus": 1,
			"payment_type": "Receive",
		},
		pluck="name",
		limit=0,
	)
	payments = defaultdict(list)
	visible = set(visible)
	for invoice, payment in sorted(links):
		if payment in visible:
			payments[invoice].append(payment)
	return payments


def related_items(doctype, link_field, orders):
	item = frappe.qb.DocType(f"{doctype} Item")
	return frappe.qb.from_(item).where(
		(item.parenttype == doctype)
		& (item.parentfield == "items")
		& (item.docstatus == 1)
		& item[link_field].isin(orders)
	)


def settled_orders(orders):
	if not orders:
		return set()
	doctype, link_field = RELATED_DOCUMENTS["billing"]
	item = frappe.qb.DocType(f"{doctype} Item")
	invoice = frappe.qb.DocType(doctype)
	rows = (
		related_items(doctype, link_field, orders)
		.join(invoice)
		.on(invoice.name == item.parent)
		.where((invoice.docstatus == 1) & (invoice.is_return == 0))
		.select(item[link_field], invoice.outstanding_amount)
		.distinct()
		.run()
	)
	precision = get_currency_precision()
	billed = {order for order, _ in rows}
	unpaid = {order for order, outstanding in rows if flt(outstanding, precision) > 0}
	return billed - unpaid
