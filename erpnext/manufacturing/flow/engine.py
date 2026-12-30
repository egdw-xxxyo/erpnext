from functools import wraps

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime

from erpnext.manufacturing.flow import (
	actions,
	active_order,
	buttons,
	counted,
	marking,
	parts,
	printing,
	requirements,
	routes,
	sampling,
	stock,
)

RESULTS = ("Passed", "Repair")
LIVE_WORK_ORDER = ("Not Started", "In Process")
CLOSED = ("Free", "Under Repair", "Scrapped", "Ready", "Merged", "Completed")


def atomic(action):
	@wraps(action)
	def run(*args, **kwargs):
		point = f"flow_{frappe.generate_hash(length=8)}"
		frappe.db.savepoint(point)
		try:
			return action(*args, **kwargs)
		except Exception:
			frappe.db.rollback(save_point=point)
			raise

	return run


def serial_at_stage(line):
	return bool(line) and bool(frappe.db.get_value("Production Line", line, "serial_at_stage"))


def open_row(unit):
	return next((row for row in unit.stages if not row.finished_on), None)


def wip(unit):
	return frappe.db.get_value("Production Line", unit.production_line, "wip_warehouse")


def material_qty(unit):
	return sum(flt(row.qty) for row in unit.components if row.batch_no)


def working_status(unit):
	return "Manufactured" if unit.stock_entry else "In Work"


def _attempt(unit, stage_no):
	return 1 + sum(1 for row in unit.stages if row.stage_no == stage_no and row.result != "Cancelled")


@atomic
def open_shift(employee, workplace):
	current = frappe.db.get_value(
		"Production Shift", {"employee": employee, "status": "Open"}, ["name", "workplace"], as_dict=True
	)
	if current and current.workplace == workplace:
		return current.name
	if current:
		_end_shift(current.name, now_datetime())
	shift = frappe.get_doc(
		{
			"doctype": "Production Shift",
			"employee": employee,
			"workplace": workplace,
			"started_on": now_datetime(),
		}
	)
	shift.insert(ignore_permissions=True)
	return shift.name


def current_shift(employee):
	return frappe.db.get_value("Production Shift", {"employee": employee, "status": "Open"}, "name")


@atomic
def close_shift(employee):
	shift = current_shift(employee)
	if not shift:
		return None
	return _end_shift(shift, now_datetime())


def _end_shift(shift, at):
	doc = frappe.get_doc("Production Shift", shift)
	doc.close(at)
	printing.end_of_shift(shift, at)
	return doc


def _hand_over(row, employee):
	if not employee or employee == row.employee:
		return
	row.update({"employee": employee, "shift": current_shift(employee), "started_by": row.employee})


def check_work_order(work_order):
	wo = frappe.db.get_value(
		"Work Order",
		work_order,
		["name", "docstatus", "status", "production_line", "bom_no", "production_item"],
		as_dict=True,
	)
	if not wo or wo.docstatus != 1 or wo.status not in LIVE_WORK_ORDER:
		frappe.throw(_("Work Order {0} is not running").format(work_order))
	if not serial_at_stage(wo.production_line):
		frappe.throw(_("Work Order {0} belongs to a line that does not track units").format(work_order))
	return wo


def check_free_unit(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	if unit.status != "Free":
		frappe.throw(_("Unit {0} is already in use").format(unit_name))
	return unit


def first_stage(work_order, workplace, unit_name):
	wo = check_work_order(work_order)
	route = routes.active_route(wo.bom_no)
	requirements.check_layout(route, wo.bom_no)
	stage = routes.entry(route, workplace, wo.bom_no, unit_name)
	active_order.check_room(wo.name, stage)
	if stage.branch:
		marking.check_not_blank(unit_name)
	else:
		marking.check_marked(route, wo.name, unit_name)
	return wo, route, stage


def _check_machine_type(unit, stage, workstation):
	needed = frappe.db.get_value(
		"BOM Operation",
		{"parent": routes.unit_bom(unit), "parenttype": "BOM", "operation": stage.operation},
		"workstation_type",
	)
	actual = needed and frappe.db.get_value("Workstation", workstation, "workstation_type")
	if needed and actual != needed:
		frappe.throw(
			_("Machine {0} is of type {1}, stage {2} needs {3}").format(
				workstation, actual or "-", stage.stage_name, needed
			)
		)


def _check_machine(unit, stage, workstation):
	if not stage.needs_workstation:
		return
	if not workstation:
		frappe.throw(_("Stage {0} runs on a machine: scan the machine").format(stage.stage_name))
	if frappe.db.get_value("Workstation", workstation, "disabled") != 0:
		frappe.throw(_("Machine {0} is not available").format(workstation))
	_check_machine_type(unit, stage, workstation)


def running_on(workstation):
	return frappe.get_all(
		"Production Unit Stage",
		filters={
			"workstation": workstation,
			"parenttype": "Production Unit",
			"finished_on": ("is", "not set"),
		},
		pluck="parent",
	)


def check_workable(unit):
	if unit.status in CLOSED:
		frappe.throw(
			_("Unit {0} cannot be worked on: {1}").format(
				unit.name, _(unit.status, context="Production Unit")
			)
		)


def stage_here(unit_name, workplace, work_order=None):
	unit = frappe.get_doc("Production Unit", unit_name)
	if unit.status == "Free":
		return first_stage(work_order, workplace, unit_name)[2]
	check_workable(unit)
	return routes.workplace_stage(unit.route, workplace, unit.next_stage, unit_name)


def _append_row(unit, stage, workplace, employee, workstation):
	_check_machine(unit, stage, workstation)
	unit.append(
		"stages",
		{
			"stage_no": stage.idx,
			"stage_name": stage.stage_name,
			"operation": stage.operation,
			"attempt": _attempt(unit, stage.idx),
			"inspection_required": int(sampling.required(unit, stage)),
			"employee": employee,
			"workplace": workplace,
			"workstation": workstation,
			"shift": current_shift(employee),
			"started_on": now_datetime(),
		},
	)


def _rewind_out(unit, row):
	source = frappe.get_doc("Production Unit", row.rewound_from, for_update=True)
	part = next((c for c in source.components if c.name == row.rewound_row), None)
	if not part or not part.warehouse or flt(part.qty) < flt(row.qty):
		frappe.throw(_("Unit {0} under repair has no material left to rewind").format(source.name))
	part.qty = flt(part.qty) - flt(row.qty)
	part.warehouse = part.warehouse if part.qty > 0 else None
	source.material_qty = material_qty(source)
	source.save(ignore_permissions=True)
	source.add_comment(
		"Info", _("{0} {1} rewound onto unit {2}").format(flt(row.qty, 3), row.uom or "", unit.name)
	)
	row.source_warehouse = None
	unit.rewound_from = unit.rewound_from or source.name


def add_components(unit, components, stage_no):
	at = now_datetime()
	rows = [
		unit.append("components", {"stage_no": stage_no, **c, "reserved": 1, "added_on": at})
		for c in components
	]
	unit.material_qty = material_qty(unit)
	unit.save(ignore_permissions=True)
	return rows


def held(unit):
	return [row for row in unit.components if row.reserved]


def _book(unit, stage):
	rows = held(unit)
	used = [row for row in rows if flt(row.qty) > 0]
	[_rewind_out(unit, row) for row in used if row.rewound_from]
	stock.move_components(
		unit, used, wip(unit), _("Unit {0}: components for stage {1}").format(unit.name, stage.stage_name)
	)
	[row.update({"warehouse": None}) for row in rows if flt(row.qty) <= 0]
	[row.update({"reserved": 0}) for row in rows]
	unit.material_qty = material_qty(unit)


@atomic
def start_unit(unit_name, work_order, workplace, employee, workstation=None, components=()):
	unit = check_free_unit(unit_name)
	wo, route, stage = first_stage(work_order, workplace, unit_name)
	unit.update(
		{
			"status": "In Work",
			"work_order": wo.name,
			"item_code": wo.production_item,
			"production_line": wo.production_line,
			"route": route,
			"branch": stage.branch,
			"next_stage": stage.idx,
			"current_operation": stage.operation,
		}
	)
	_append_row(unit, stage, workplace, employee, workstation)
	unit.save(ignore_permissions=True)
	add_components(unit, components, stage.idx)
	_started(unit, stage)
	return unit


def _started(unit, stage):
	if stage.needs_workstation:
		requirements.check_complete(unit, stage)
	_note_all(unit, actions.run(actions.START, unit, stage, row=open_row(unit)))


def on_machines(workplace):
	stage = frappe.qb.DocType("Production Unit Stage")
	unit = frappe.qb.DocType("Production Unit")
	return (
		frappe.qb.from_(stage)
		.join(unit)
		.on(unit.name == stage.parent)
		.select(stage.parent.as_("unit"), stage.workstation)
		.where(stage.workplace == workplace)
		.where(stage.workstation.isnotnull() & (stage.workstation != ""))
		.where(stage.finished_on.isnull())
		.where(unit.status.isin(["In Work", "Under Repair"]))
		.orderby(stage.started_on)
		.run(as_dict=True)
	)


def open_on_workplace(unit_name, workplace):
	row = open_row(frappe.get_doc("Production Unit", unit_name))
	return row if row and row.workplace == workplace else None


@atomic
def start_stage(unit_name, workplace, employee, workstation=None, components=()):
	unit = frappe.get_doc("Production Unit", unit_name)
	check_workable(unit)
	row = open_row(unit)
	if row:
		frappe.throw(_("Unit {0} is still on stage {1}").format(unit_name, row.stage_name))
	stage = routes.workplace_stage(unit.route, workplace, unit.next_stage, unit_name)
	unit.status = working_status(unit)
	unit.current_operation = stage.operation
	_append_row(unit, stage, workplace, employee, workstation)
	unit.save(ignore_permissions=True)
	add_components(unit, components, stage.idx)
	_started(unit, stage)
	return unit


def _started_row(unit):
	row = open_row(unit)
	if not row:
		frappe.throw(_("Unit {0} has no stage in progress").format(unit.name))
	return row


BUTTONS = {
	"allow_repair": "Send to Repair",
	"allow_cancel": "Cancel the Stage",
}


def check_button(stage, flag):
	if not stage.get(flag):
		frappe.throw(
			_("Stage {0} has no «{1}» button: enable it on the stage of the route").format(
				stage.stage_name, _(BUTTONS[flag])
			)
		)


@atomic
def cancel_stage(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = _started_row(unit)
	stage = routes.stage(unit.route, row.stage_no)
	check_button(stage, "allow_cancel")
	row.update({"finished_on": now_datetime(), "result": "Cancelled"})
	unit.set("components", [c for c in unit.components if not c.reserved])
	unit.material_qty = material_qty(unit)
	if row.attempt == 1:
		_take_parts_out(unit, stage)
	if _untouched(unit):
		unit.update(NEW_UNIT)
	unit.save(ignore_permissions=True)
	return unit


NEW_UNIT = {
	"status": "Free",
	"work_order": None,
	"item_code": None,
	"production_line": None,
	"route": None,
	"branch": None,
	"next_stage": 0,
	"current_operation": None,
	"rewound_from": None,
}


def _untouched(unit):
	return (
		not unit.components
		and all(row.result == "Cancelled" for row in unit.stages)
		and not parts.of(unit.name)
	)


def _take_parts_out(unit, stage):
	joining = {row.branch_name for row in routes.joining(unit.route, stage.operation, routes.unit_bom(unit))}
	[
		parts.detach(unit, name, "Ready")
		for name in parts.of(unit.name)
		if frappe.db.get_value("Production Unit", name, "branch") in joining
	]


def _added_during(unit, row):
	stages = requirements._consumed_at(unit, row.stage_no)
	return [
		c
		for c in unit.components
		if c.stage_no in stages and c.added_on and get_datetime(c.added_on) >= get_datetime(row.started_on)
	]


def undoable(unit, workplace):
	if open_row(unit) or unit.status not in ("In Work", "Ready"):
		return None
	row = next((r for r in reversed(unit.stages) if r.result != "Cancelled"), None)
	if not row or row.result != "Passed" or row.workplace != workplace:
		return None
	if actions.hooks_of(unit.route, row.operation, actions.AFTER_PASS):
		return None
	added = _added_during(unit, row)
	return row if all(c.warehouse and c.source_warehouse for c in added) else None


@atomic
def reopen_stage(unit_name, workplace):
	unit = frappe.get_doc("Production Unit", unit_name, for_update=True)
	row = undoable(unit, workplace)
	if not row:
		frappe.throw(_("The last stage of unit {0} cannot be undone here").format(unit_name))
	added = _added_during(unit, row)
	[
		stock.move_components(
			unit,
			[c for c in added if c.source_warehouse == warehouse],
			warehouse,
			_("Unit {0}: stage {1} reopened").format(unit_name, row.stage_name),
		)
		for warehouse in dict.fromkeys(c.source_warehouse for c in added)
	]
	[c.update({"reserved": 1}) for c in added]
	passed = [r.stage_no for r in unit.stages if r.result == "Passed" and r.name != row.name]
	row.update({"finished_on": None, "result": None, "qty": 0, "reason": None})
	unit.update(
		{
			"status": "In Work",
			"current_stage": passed[-1] if passed else 0,
			"next_stage": row.stage_no,
			"current_operation": row.operation,
		}
	)
	unit.save(ignore_permissions=True)
	return unit


@atomic
def finish_stage(unit_name, result, reason=None, quality_inspection=None, employee=None, repair_reason=None):
	if result not in RESULTS:
		frappe.throw(_("Unknown stage result {0}").format(result))
	unit = frappe.get_doc("Production Unit", unit_name)
	row = _started_row(unit)
	stage = routes.stage(unit.route, row.stage_no)
	if result == "Repair":
		check_button(stage, "allow_repair")
	row.quality_inspection = quality_inspection or row.quality_inspection
	if result == "Passed":
		_check_pass(unit, row, stage)
		add_components(unit, requirements.unscanned(unit, row.stage_no), row.stage_no)
	_hand_over(row, employee)
	row.update(
		{
			"finished_on": now_datetime(),
			"result": result,
			"qty": unit.material_qty,
			"reason": reason,
			"repair_reason": repair_reason,
		}
	)
	OUTCOMES[result](unit, row, stage)
	unit.save(ignore_permissions=True)
	return unit


def _check_pass(unit, row, stage):
	requirements.check_complete(unit, stage)
	parts.check_joined(unit, stage)
	_note_all(unit, counted.check_ready(unit, stage))
	if row.inspection_required and not row.quality_inspection:
		frappe.throw(_("Record the measurement of stage {0} first").format(stage.stage_name))
	if (
		row.quality_inspection
		and frappe.db.get_value("Quality Inspection", row.quality_inspection, "status") == "Rejected"
	):
		frappe.throw(_("Measurement {0} failed: send the unit to repair").format(row.quality_inspection))
	_note_all(unit, actions.run(actions.BEFORE_PASS, unit, stage, row=row))


def latest_inspection(unit):
	return next((row.quality_inspection for row in reversed(unit.stages) if row.quality_inspection), None)


def _note_all(unit, messages):
	unit.flags.notes = [*notes(unit), *(message for message in messages if isinstance(message, str))]


def notes(unit):
	return unit.flags.notes or []


def _passed(unit, row, stage):
	_book(unit, stage)
	upcoming = routes.following(unit, row.stage_no)
	unit.update({"current_stage": row.stage_no, "next_stage": upcoming.idx if upcoming else 0})
	_note_all(unit, actions.run(actions.AFTER_PASS, unit, stage, row=row))
	unit.status = working_status(unit) if upcoming else "Ready" if unit.branch else "Completed"


def in_stock(unit):
	return [row for row in unit.components if row.warehouse]


def _return_rest(unit, component, qty):
	if component.reserved:
		component.qty = flt(component.qty) - qty
		return
	stock.return_part(
		unit, component, qty, _("Unit {0}: unused material returned at repair").format(unit.name)
	)


def _cut(unit, row, cut):
	[
		_return_rest(unit, component, flt(component.qty) - cut["keep"][component.name])
		for component in unit.components
		if component.name in cut["keep"] and flt(component.qty) > cut["keep"][component.name]
	]
	unit.material_qty = material_qty(unit)
	row.update({"qty": cut["qty"], "reason": row.reason or cut["reason"]})


def _repair(unit, row, stage, broken=False):
	_book(unit, stage)
	unit.update({"status": "Under Repair", "repair_note": row.reason})
	_note_all(unit, actions.run(actions.REPAIR, unit, stage, row=row, broken=broken))


@atomic
def press_button(unit_name, button_name, answers=None, employee=None, workplace=None):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = _started_row(unit)
	stage = routes.stage(unit.route, row.stage_no)
	button = buttons.of_stage(stage, button_name)
	answers = frappe._dict(answers or {})
	buttons.check_answers(button, answers)
	row.reason = answers.comment
	found = actions.run(
		actions.BUTTON,
		unit,
		stage,
		button=button.name,
		row=row,
		answers=answers,
		length=answers.qty,
		employee=employee or row.employee,
		workplace=workplace or row.workplace,
	)
	cuts = [part for part in found if isinstance(part, dict) and "keep" in part]
	[_cut(unit, row, cut) for cut in cuts]
	_note_all(unit, [row.reason if cuts else None, *found])
	if button.outcome == buttons.TO_REPAIR:
		_hand_over(row, employee)
		row.update(
			{
				"finished_on": now_datetime(),
				"result": "Repair",
				"qty": unit.material_qty,
				"reason": row.reason or button.name,
				"repair_reason": answers.reason,
			}
		)
		_repair(unit, row, stage, broken=bool(cuts))
	unit.save(ignore_permissions=True)
	return unit


OUTCOMES = {"Passed": _passed, "Repair": _repair}
