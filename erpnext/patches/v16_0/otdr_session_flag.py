import frappe

from erpnext.devices.scripts.fo_reel_workplace_v1 import INVENTORY_SCRIPT, RECEIVING_SCRIPT


def execute():
	frappe.reload_doc("devices", "doctype", "workplace_script")
	[
		frappe.db.set_value("Workplace Script", name, "otdr_session", 1, update_modified=False)
		for name in (RECEIVING_SCRIPT, INVENTORY_SCRIPT)
		if frappe.db.exists("Workplace Script", name)
	]
