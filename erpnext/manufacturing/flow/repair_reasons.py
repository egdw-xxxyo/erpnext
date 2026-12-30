import frappe

from erpnext.manufacturing.flow import engine


def _operation_of(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	return row.operation if row else None


def for_operation(operation):
	reasons = frappe.get_all("Repair Reason", filters={"enabled": 1}, pluck="name", order_by="reason_name")
	bound = frappe.get_all(
		"Repair Reason Operation", filters={"parenttype": "Repair Reason"}, fields=["parent", "operation"]
	)
	limited = {row.parent for row in bound}
	mine = {row.parent for row in bound if row.operation == operation}
	return [name for name in reasons if name not in limited or name in mine]


def for_unit(unit_name):
	return (
		for_operation(_operation_of(unit_name))
		if unit_name and frappe.db.exists("Production Unit", unit_name)
		else []
	)
