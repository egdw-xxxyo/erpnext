import frappe

from erpnext.manufacturing.flow import (
	blank_post,
	buttons,
	counted,
	next_step,
	nonconforming,
	repair_reasons,
	scanner,
)

NAME = "Етап маршруту"

STATES = [
	{"state": scanner.IDLE, "label": "Очікування виробу", "is_initial": 1},
	{"state": scanner.MACHINE, "label": "Завантаження станка"},
	{"state": scanner.IN_STAGE, "label": "Етап у роботі"},
	{"state": buttons.STATE, "label": "Кнопка: відповідь працівника"},
	{"state": scanner.REPAIRING, "label": "Ремонт: чому"},
]

BACK_TO_STAGE = "Назад до етапу"
END_SHIFT_CONFIRM = (
	"Завершити зміну?" "[ Етап виробу {unit} лишиться відкритим: щоб продовжити, проскануйте виріб знову.]"
)

COMMANDS = [
	(scanner.IDLE, scanner.CANCEL, scanner.IN_STAGE, None, "Повернути останній етап"),
	(scanner.IDLE, scanner.END_SHIFT, scanner.IDLE, END_SHIFT_CONFIRM),
	(scanner.IDLE, blank_post.OK, scanner.IDLE),
	(scanner.IDLE, blank_post.BAD, scanner.IDLE),
	(scanner.IDLE, counted.RECORD, scanner.IDLE),
	(scanner.IDLE, counted.UNDO, scanner.IDLE),
	(scanner.IN_STAGE, scanner.DONE, scanner.IDLE),
	(scanner.IN_STAGE, scanner.REPAIR, scanner.REPAIRING),
	(scanner.REPAIRING, scanner.REPAIR, scanner.IDLE),
	(scanner.REPAIRING, scanner.CANCEL, scanner.IN_STAGE, None, BACK_TO_STAGE),
	(buttons.STATE, scanner.DONE, scanner.IN_STAGE),
	(buttons.STATE, scanner.CANCEL, scanner.IN_STAGE, None, BACK_TO_STAGE),
	(scanner.IN_STAGE, scanner.CANCEL, scanner.IDLE),
	(scanner.IN_STAGE, scanner.END_SHIFT, scanner.IDLE, END_SHIFT_CONFIRM),
	(scanner.MACHINE, scanner.CANCEL, scanner.IDLE, None, "Назад"),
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
		"key": counted.OPERATION,
		"label": "Етап гілки",
		"fieldtype": "Link",
		"link_doctype": "Operation",
		"link_filters": '{"_counted_operations": 1}',
		"show_in_app": 1,
		"app_editable": 1,
		"keep_on_timeout": 1,
		"editable_in_states": scanner.IDLE,
	},
	{
		"key": counted.QTY,
		"label": "Зроблено, шт",
		"fieldtype": "Int",
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": scanner.IDLE,
	},
	{
		"key": counted.REJECTED,
		"label": "Брак, шт",
		"fieldtype": "Int",
		"show_in_app": 1,
		"app_editable": 1,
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
		"key": "repair_reason",
		"label": "Дефект",
		"fieldtype": "Link",
		"link_doctype": "Repair Reason",
		"link_filters": '{"_repair_reasons_of": "{unit}"}',
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": f"{scanner.IN_STAGE}\n{scanner.REPAIRING}\n{buttons.STATE}",
	},
	{
		"key": "repair_comment",
		"label": "Коментар до ремонту",
		"fieldtype": "Data",
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": f"{scanner.IN_STAGE}\n{scanner.REPAIRING}\n{buttons.STATE}",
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
}
STAGE_STATES = (scanner.IN_STAGE, buttons.STATE, scanner.REPAIRING)
REASON_FIELDS = ("repair_reason", "repair_comment")


def _stage_of(unit_name):
	from erpnext.manufacturing.flow import engine, routes

	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	return routes.stage(unit.route, row.stage_no) if row else None


def _asked(session, button):
	if session.state == scanner.REPAIRING or (button and button.asks == buttons.REASON):
		return list(REASON_FIELDS)
	return [buttons.QTY_FIELD] if button and button.asks == buttons.QUANTITY else []


def _can_reopen(session):
	from erpnext.manufacturing.flow import engine

	last = session.context.get("last")
	if not last or not frappe.db.exists("Production Unit", last):
		return False
	return bool(engine.undoable(frappe.get_doc("Production Unit", last), session.workplace))


def session_panel(session):
	if session.script != NAME:
		return {}
	button = buttons.in_session(session.context) if session.state == buttons.STATE else None
	asked = _asked(session, button)
	fields = {
		"hidden_fields": [key for key in REASON_FIELDS if key not in asked],
		"step_fields": asked,
		"next_step": next_step.of_session(session),
	}
	if (session.state or scanner.IDLE) == scanner.IDLE and not _can_reopen(session):
		return {**fields, "hidden_commands": [scanner.CANCEL]}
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
	here = {row.name for row in buttons.on_stage(stage.parent, stage.operation)} if stage else set()
	off = [*off, *(row.command for row in buttons.enabled() if row.name not in here)]
	if button and button.asks == buttons.PART:
		off = [*off, scanner.DONE]
	return {
		**fields,
		**({"hidden_commands": off} if off else {}),
		**({"command_labels": {scanner.DONE: buttons.confirm_label(button)}} if button else {}),
		**_stage_choices(session, unit, stage),
		**_otdr_simulator(session, unit, stage),
		**_inspection(session, unit, stage),
	}


def _stage_choices(session, unit, stage):
	if session.state != scanner.IN_STAGE or not stage:
		return {}
	return {
		**(
			{
				"repair": {
					"command": scanner.REPAIR,
					"reasons": repair_reasons.for_operation(stage.operation),
				}
			}
			if stage.allow_repair
			else {}
		),
		"buttons": buttons.view(frappe.get_doc("Production Unit", unit), stage),
		"written_off": nonconforming.written_off(frappe.get_doc("Production Unit", unit)),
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
		"commands": [*COMMANDS, *buttons.commands(scanner.IN_STAGE, scanner.IDLE)],
		"context_fields": CONTEXT_FIELDS,
		"on_scan": on_scan,
		"on_measurement": on_measurement,
		"hold_on_timeout": hold_on_timeout,
	}
