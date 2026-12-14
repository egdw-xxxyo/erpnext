import frappe

from erpnext.manufacturing.flow import scanner

NAME = "Етап маршруту"

STATES = [
	{"state": scanner.IDLE, "label": "Очікування виробу", "is_initial": 1},
	{"state": scanner.MACHINE, "label": "Завантаження станка"},
	{"state": scanner.IN_STAGE, "label": "Етап у роботі"},
	{"state": scanner.BROKEN, "label": "Обрив: скільки лишається"},
]

COMMANDS = [
	(scanner.IDLE, scanner.CANCEL, scanner.IN_STAGE),
	(scanner.IDLE, scanner.END_SHIFT, scanner.IDLE),
	(scanner.IN_STAGE, scanner.DONE, scanner.IDLE),
	(scanner.IN_STAGE, scanner.REPAIR, scanner.IDLE),
	(scanner.IN_STAGE, scanner.BREAK, scanner.BROKEN),
	(scanner.IN_STAGE, scanner.CANCEL, scanner.IDLE),
	(scanner.IN_STAGE, scanner.END_SHIFT, scanner.IDLE),
	(scanner.BROKEN, scanner.DONE, scanner.IDLE),
	(scanner.BROKEN, scanner.CANCEL, scanner.IN_STAGE),
	(scanner.MACHINE, scanner.CANCEL, scanner.IDLE),
]

CONTEXT_FIELDS = [
	{
		"key": "work_order",
		"label": "Наряд",
		"fieldtype": "Link",
		"link_doctype": "Work Order",
		"show_in_app": 1,
		"app_editable": 1,
		"is_primary": 1,
		"keep_on_timeout": 1,
		"editable_in_states": scanner.IDLE,
	},
	{
		"key": "unit",
		"label": "Виріб",
		"fieldtype": "Link",
		"link_doctype": "Production Unit",
		"show_in_app": 1,
	},
	{
		"key": "break_qty",
		"label": "Обрив: лишається на виробі",
		"fieldtype": "Float",
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": scanner.BROKEN,
	},
]


def serves_route(workplace):
	active = frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
	mine = frappe.get_all(
		"Workplace Operation", filters={"parent": workplace, "parenttype": "Workplace"}, pluck="operation"
	)
	return bool(
		active
		and mine
		and frappe.db.exists(
			"Process Route Stage",
			{"parenttype": "Process Route", "parent": ("in", active), "operation": ("in", mine)},
		)
	)


def on_scan(e):
	return scanner.on_scan(e, e.state.name or scanner.IDLE)


def on_measurement(e):
	return scanner.on_measurement(e)


def flow():
	return {
		"name": NAME,
		"applies": serves_route,
		"states": STATES,
		"commands": COMMANDS,
		"context_fields": CONTEXT_FIELDS,
		"on_scan": on_scan,
		"on_measurement": on_measurement,
	}
