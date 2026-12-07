import frappe

from erpnext.setup.sidebar_links import add_links

STOCK_REPORT = "BOM Stock Analysis"
REPORT = "BOM Capacity Analysis"


def after_migrate():
	if frappe.db.exists("Report", STOCK_REPORT):
		frappe.db.set_value("Report", STOCK_REPORT, "disabled", 1, update_modified=False)
	add_links(
		"Manufacturing",
		"BOM",
		({"label": REPORT, "link_to": REPORT, "link_type": "Report", "icon": "chart"},),
	)
