import frappe


def _hooked(route):
	return set(
		frappe.get_all(
			"Process Route Hook",
			filters={"parent": route, "parenttype": "Process Route", "event": "Break"},
			pluck="operation",
		)
	)


def _with_parts(route):
	boms = frappe.get_all(
		"Process Route BOM", filters={"parent": route, "parenttype": "Process Route"}, pluck="bom"
	)
	return set(
		frappe.get_all(
			"BOM Item",
			filters={"parent": ("in", boms or [""]), "parenttype": "BOM", "operation": ("is", "set")},
			pluck="operation",
		)
	)


def execute():
	frappe.reload_doc("manufacturing", "doctype", "process_route_stage")
	for route in frappe.get_all("Process Route", pluck="name"):
		hooked, parts = _hooked(route), _with_parts(route)
		for row in frappe.get_all(
			"Process Route Stage",
			filters={"parent": route, "parenttype": "Process Route"},
			fields=["name", "operation"],
		):
			frappe.db.set_value(
				"Process Route Stage",
				row.name,
				{
					"allow_repair": 1,
					"allow_cancel": 1,
					"allow_break": int(row.operation in hooked),
					"allow_unfit": int(row.operation in parts),
				},
				update_modified=False,
			)
