import frappe

from erpnext.manufacturing.flow.scanner import COMMANDS, REPAIR


def execute():
	old = frappe.db.get_value("Scanner Command", {"barcode_id": REPAIR}, "name")
	new = COMMANDS[REPAIR][0]
	if old and old != new and not frappe.db.exists("Scanner Command", new):
		frappe.rename_doc("Scanner Command", old, new, force=True)
