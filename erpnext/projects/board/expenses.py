"""Costs written off to a task straight from the Project Board.

A consumable row takes the item's price at the moment it is added and keeps it: later price
changes do not touch rows already written. Other rows are a name, a price and a quantity.
Purchase invoices are not copied here, they are tagged with the task (`custom_task`).
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

KINDS = ("Consumable", "Other")


def validate_task(doc, method=None):
	user = frappe.session.user
	for row in doc.get("custom_expenses") or []:
		if row.kind == "Consumable" and row.item_code:
			if not row.description or not row.uom:
				item = frappe.get_cached_value(
					"Item", row.item_code, ["item_name", "stock_uom"], as_dict=True
				)
				row.description = row.description or (item and item.item_name) or row.item_code
				row.uom = row.uom or (item and item.stock_uom)
		row.amount = flt(flt(row.qty) * flt(row.rate), 2)
		if not row.added_on:
			row.added_on = now_datetime()
			row.added_by = user


def item_rate(item_code, company=None):
	"""What one unit costs today: stock valuation, else the item's last purchase or buying price."""
	rows = frappe.db.sql(
		"""
		select sum(b.stock_value) / nullif(sum(b.actual_qty), 0)
		from `tabBin` b
		join `tabWarehouse` w on w.name = b.warehouse
		where b.item_code = %(item)s and b.actual_qty > 0
			and (%(company)s is null or w.company = %(company)s)
		""",
		{"item": item_code, "company": company or None},
	)
	rate = flt(rows[0][0]) if rows else 0
	if rate:
		return rate
	item = frappe.get_cached_value("Item", item_code, ["valuation_rate", "last_purchase_rate"], as_dict=True)
	if item and (flt(item.valuation_rate) or flt(item.last_purchase_rate)):
		return flt(item.valuation_rate) or flt(item.last_purchase_rate)
	price = frappe.get_all(
		"Item Price",
		filters={"item_code": item_code, "buying": 1},
		fields=["price_list_rate"],
		order_by="valid_from desc, modified desc",
		limit=1,
	)
	return flt(price[0].price_list_rate) if price else 0


def add(task, kind, qty, rate=None, item_code=None, description=None, planned=0):
	if kind not in KINDS:
		frappe.throw(_("Unknown kind {0}").format(kind))
	qty = flt(qty)
	if qty <= 0:
		frappe.throw(_("Quantity must be greater than zero"))
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if planned and doc.status != "New":
		frappe.throw(_("Only a task in New status can have planned expenses"))
	row = {"kind": kind, "qty": qty, "planned": 1 if planned else 0}
	if kind == "Consumable":
		if not item_code:
			frappe.throw(_("Pick an item"))
		company = doc.get("company") or frappe.db.get_value("Project", doc.project, "company")
		row.update(
			{
				"item_code": item_code,
				"rate": flt(rate) if rate is not None and rate != "" else item_rate(item_code, company),
			}
		)
	else:
		description = (description or "").strip()
		if not description:
			frappe.throw(_("Name the expense"))
		row.update({"description": description, "rate": flt(rate)})
	doc.append("custom_expenses", row)
	doc.save()


def remove(task, row):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if not any(r.name == row for r in doc.get("custom_expenses") or []):
		frappe.throw(_("Expense not found"))
	doc.set("custom_expenses", [r for r in doc.custom_expenses if r.name != row])
	doc.save()


def link_invoice(task, invoice):
	"""Tag a purchase invoice with the task. The field is a plain tag, so a submitted invoice takes it too."""
	frappe.get_doc("Task", task).check_permission("write")
	pi = frappe.get_doc("Purchase Invoice", invoice)
	pi.check_permission("write")
	if pi.docstatus == 2:
		frappe.throw(_("Purchase invoice {0} is cancelled").format(invoice))
	current = pi.get("custom_task")
	if current and current != task:
		frappe.throw(_("Purchase invoice {0} is already written off to task {1}").format(invoice, current))
	frappe.db.set_value("Purchase Invoice", invoice, "custom_task", task)
	pi.add_comment("Info", _("Written off to task {0} from the Project Board").format(task))
