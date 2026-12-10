import frappe


def execute():
	if not frappe.db.table_exists("Firmware Source"):
		return
	frappe.reload_doc("manufacturing", "doctype", "firmware_source")
	frappe.db.sql("update `tabFirmware Source` set auto_release = 1")
