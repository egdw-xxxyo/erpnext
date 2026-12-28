import frappe
from frappe.utils import flt

from erpnext.accounts.utils import get_currency_precision

RELATED_DOCUMENTS = {
	"billing": ("Sales Invoice", "sales_order"),
	"shipping": ("Delivery Note", "against_sales_order"),
}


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
