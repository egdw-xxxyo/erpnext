import frappe

from erpnext.manufacturing.flow import blank_post, scanner

NAME = "Етап маршруту"

STATES = [
	{"state": scanner.IDLE, "label": "Очікування виробу", "is_initial": 1},
	{"state": scanner.MACHINE, "label": "Завантаження станка"},
	{"state": scanner.IN_STAGE, "label": "Етап у роботі"},
	{"state": scanner.BROKEN, "label": "Обрив: скільки лишається"},
	{"state": scanner.NONCONFORM, "label": "Непридатна деталь: яку списати"},
	{"state": scanner.REPAIRING, "label": "Ремонт: чому"},
]

COMMANDS = [
	(scanner.IDLE, scanner.CANCEL, scanner.IN_STAGE),
	(scanner.IDLE, scanner.END_SHIFT, scanner.IDLE),
	(scanner.IDLE, blank_post.OK, scanner.IDLE),
	(scanner.IDLE, blank_post.BAD, scanner.IDLE),
	(scanner.IN_STAGE, scanner.DONE, scanner.IDLE),
	(scanner.IN_STAGE, scanner.REPAIR, scanner.REPAIRING),
	(scanner.REPAIRING, scanner.REPAIR, scanner.IDLE),
	(scanner.REPAIRING, scanner.CANCEL, scanner.IN_STAGE),
	(scanner.IN_STAGE, scanner.BREAK, scanner.BROKEN),
	(scanner.IN_STAGE, scanner.UNFIT, scanner.NONCONFORM),
	(scanner.NONCONFORM, scanner.CANCEL, scanner.IN_STAGE),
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
		"show_in_app": 0,
		"app_editable": 1,
		"is_primary": 1,
		"keep_on_timeout": 1,
		"editable_in_states": scanner.IDLE,
	},
	{
		"key": "base_item",
		"label": "Що маркуємо",
		"fieldtype": "Link",
		"link_doctype": "Item",
		"show_in_app": 1,
		"app_editable": 1,
		"keep_on_timeout": 1,
		"preserve_on_switch": 1,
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
		"key": "unfit_qty",
		"label": "Скільки непридатних",
		"fieldtype": "Float",
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": scanner.NONCONFORM,
	},
	{
		"key": "break_qty",
		"label": "Обрив: лишається на виробі",
		"fieldtype": "Float",
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": scanner.BROKEN,
	},
	{
		"key": "repair_reason",
		"label": "Причина ремонту",
		"fieldtype": "Link",
		"link_doctype": "Repair Reason",
		"link_filters": '{"_repair_reasons_of": "{unit}"}',
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": scanner.REPAIRING,
	},
	{
		"key": "repair_comment",
		"label": "Коментар до ремонту",
		"fieldtype": "Data",
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": scanner.REPAIRING,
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


STAGE_BUTTONS = {
	"allow_repair": (scanner.REPAIR,),
	"allow_cancel": (scanner.CANCEL,),
	"allow_break": (scanner.BREAK,),
	"allow_unfit": (scanner.UNFIT,),
}
STAGE_STATES = (scanner.IN_STAGE, scanner.BROKEN, scanner.NONCONFORM, scanner.REPAIRING)


def _stage_of(unit_name):
	from erpnext.manufacturing.flow import engine, routes

	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	return routes.stage(unit.route, row.stage_no) if row else None


MODE_FIELDS = {
	"unfit_qty": scanner.NONCONFORM,
	"break_qty": scanner.BROKEN,
	"repair_reason": scanner.REPAIRING,
	"repair_comment": scanner.REPAIRING,
}


def _mode_fields(state):
	return [key for key, mode in MODE_FIELDS.items() if state != mode]


def session_panel(session):
	if session.script != NAME:
		return {}
	fields = {"hidden_fields": _mode_fields(session.state)}
	unit = session.context.get("unit")
	if session.state not in STAGE_STATES or not unit or not frappe.db.exists("Production Unit", unit):
		return fields
	stage = _stage_of(unit)
	off = [
		command
		for flag, commands in STAGE_BUTTONS.items()
		if stage and not stage.get(flag)
		for command in commands
		if not (session.state != scanner.IN_STAGE and command == scanner.CANCEL)
	]
	return {
		**fields,
		**({"hidden_commands": off} if off else {}),
		**_otdr_simulator(session, unit, stage),
		**_inspection(session, unit, stage),
	}


def _inspection(session, unit_name, stage):
	from erpnext.manufacturing.flow import engine, sampling

	if session.state != scanner.IN_STAGE or not stage or not stage.inspection:
		return {}
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	return {
		"inspection": {
			"required": bool(row and row.inspection_required),
			"every": sampling._every(stage, unit.work_order),
			"kind": stage.inspection,
			"template": stage.inspection_template,
		}
	}


def _otdr_simulator(session, unit, stage):
	from erpnext.devices import otdr_simulator

	wanted = (
		session.state == scanner.IN_STAGE
		and stage
		and stage.inspection == "Device"
		and otdr_simulator.enabled()
	)
	return {"otdr_simulator": {"serial_no": unit}} if wanted else {}


def hold_on_timeout(workplace, state):
	unit = (state.get("context") or {}).get("unit")
	return bool(
		state.get("state") not in (None, scanner.IDLE)
		and unit
		and frappe.db.exists(
			"Production Unit Stage",
			{"parent": unit, "workplace": workplace, "finished_on": ("is", "not set")},
		)
	)


def flow():
	return {
		"name": NAME,
		"applies": serves_route,
		"otdr_session": 1,
		"states": STATES,
		"commands": COMMANDS,
		"context_fields": CONTEXT_FIELDS,
		"on_scan": on_scan,
		"on_measurement": on_measurement,
		"hold_on_timeout": hold_on_timeout,
	}
