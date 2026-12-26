import frappe


def execute():
	frappe.reload_doc("manufacturing", "doctype", "process_route_stage")
	for route in frappe.get_all("Process Route", pluck="name"):
		for row in frappe.get_all(
			"Process Route Stage",
			filters={"parent": route, "parenttype": "Process Route"},
			fields=["name"],
		):
			frappe.db.set_value(
				"Process Route Stage",
				row.name,
				{
					"allow_repair": 1,
					"allow_cancel": 1,
				},
				update_modified=False,
			)
