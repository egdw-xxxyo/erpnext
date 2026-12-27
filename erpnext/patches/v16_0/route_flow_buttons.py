import frappe

from erpnext.manufacturing.flow import setup

BREAK = "Обрив"
UNFIT = "Непридатна деталь"


def _operations_with(field, route):
	if not frappe.db.has_column("Process Route Stage", field):
		return set()
	return set(
		frappe.get_all(
			"Process Route Stage",
			filters={"parent": route, "parenttype": "Process Route", field: 1},
			pluck="operation",
		)
	)


def _hooks(route, **filters):
	return frappe.get_all(
		"Process Route Hook",
		filters={"parent": route, "parenttype": "Process Route", **filters},
		fields=["name", "operation"],
	)


def _add(route, table, doctype, values):
	key = {"parent": route, "parenttype": "Process Route", "parentfield": table}
	if frappe.db.exists(doctype, {**key, **values}):
		return
	frappe.get_doc(
		{"doctype": doctype, **key, "idx": frappe.db.count(doctype, key) + 1, **values}
	).db_insert()


def _move(route):
	breaks = _hooks(route, event="Break")
	for operation in {row.operation for row in breaks} | _operations_with("allow_break", route):
		_add(route, "stage_buttons", "Process Route Button", {"operation": operation, "button": BREAK})
	for row in breaks:
		frappe.db.set_value(
			"Process Route Hook", row.name, {"event": "Button", "button": BREAK}, update_modified=False
		)
	for operation in _operations_with("allow_unfit", route):
		_add(route, "stage_buttons", "Process Route Button", {"operation": operation, "button": UNFIT})
		_add(
			route,
			"stage_hooks",
			"Process Route Hook",
			{"operation": operation, "event": "Button", "button": UNFIT, "action": "write_off_part"},
		)


def _refresh_hook(name):
	if not frappe.db.exists("Flow Hook", name):
		return
	doc = frappe.get_doc("Flow Hook", name)
	seed = setup.hook_seed(name)
	if doc.creation == doc.modified:
		doc.update({key: seed[key] for key in ("label", "description", "script", "params")})
	doc.set(
		"events",
		[{"event": "Button"} if row.event == "Break" else {"event": row.event} for row in doc.events],
	)
	doc.save(ignore_permissions=True)


def execute():
	for name in (
		"flow_button",
		"flow_hook_event",
		"process_route_button",
		"process_route_hook",
		"process_route",
	):
		frappe.reload_doc("manufacturing", "doctype", name)
	for hook in frappe.get_all("Flow Hook Event", filters={"event": "Break"}, pluck="parent", distinct=True):
		_refresh_hook(hook)
	setup.seed_buttons()
	setup.seed_hooks()
	for route in frappe.get_all("Process Route", pluck="name"):
		_move(route)
	frappe.clear_cache(doctype="Process Route")
