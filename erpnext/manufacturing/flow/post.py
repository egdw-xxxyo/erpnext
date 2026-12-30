import json

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import (
	buttons,
	engine,
	measure,
	nonconforming,
	parts,
	repair_reasons,
	requirements,
	routes,
)
from erpnext.manufacturing.flow import components as flow_components

MANAGER_ROLES = ("Manufacturing Manager", "System Manager")
HISTORY = 12


def _employee():
	employee = frappe.db.get_value(
		"Employee", {"user_id": frappe.session.user}, ["name", "employee_name"], as_dict=True
	)
	if not employee:
		frappe.throw(_("Your user is not linked to an employee"))
	return employee


def _manager():
	return bool(set(MANAGER_ROLES) & set(frappe.get_roles()))


def _check_workplace(workplace, employee):
	from erpnext.devices.otdr_measurement_api import _assert_workplace_allowed

	_assert_workplace_allowed(workplace, employee)


def resolve_unit(code):
	code = (code or "").strip()
	name = (frappe.db.exists("Production Unit", code) and code) or frappe.db.get_value(
		"Serial No", code, "production_unit"
	)
	if not name:
		frappe.throw(_("{0} is not a production unit or its serial number").format(code))
	return name


def _route_workplaces():
	operations = set(
		frappe.get_all(
			"Process Route Stage",
			filters={"parenttype": "Process Route", "parent": ("in", _active_routes())},
			pluck="operation",
		)
	)
	return {
		row.parent
		for row in frappe.get_all(
			"Workplace Operation", filters={"parenttype": "Workplace"}, fields=["parent", "operation"]
		)
		if row.operation in operations
	}


def _active_routes():
	return frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name") or [""]


def _workplaces(employee):
	served = _route_workplaces()
	mine = (
		set(frappe.get_all("Workplace", filters={"is_active": 1}, pluck="name"))
		if _manager()
		else set(
			frappe.get_all(
				"Workplace Employee",
				filters={"parenttype": "Workplace", "employee": employee},
				pluck="parent",
			)
		)
	)
	return sorted(served & mine)


@frappe.whitelist()
def context():
	employee = _employee()
	shift = frappe.db.get_value(
		"Production Shift",
		{"employee": employee.name, "status": "Open"},
		["name", "workplace", "started_on"],
		as_dict=True,
	)
	return {
		"employee": employee.name,
		"employee_name": employee.employee_name,
		"workplaces": _workplaces(employee.name),
		"shift": shift,
	}


@frappe.whitelist()
def work_orders(workplace: str):
	employee = _employee()
	_check_workplace(workplace, employee.name)
	orders = frappe.get_all(
		"Work Order",
		filters={"docstatus": 1, "status": ("in", engine.LIVE_WORK_ORDER), "production_line": ("is", "set")},
		fields=["name", "production_item", "item_name", "bom_no", "production_line", "qty", "produced_qty"],
		order_by="creation desc",
		limit=50,
	)
	return [
		{**order, "machine": first.needs_workstation, "load": load}
		for order in orders
		if engine.serial_at_stage(order.production_line)
		for first in [_first_here(order, workplace)]
		if first
		for load in [_load(first, order.name)]
	]


def _first_here(order, workplace):
	route = routes.find_route(order.bom_no)
	try:
		return route and routes.entry(route, workplace, order.bom_no, "")
	except frappe.ValidationError:
		frappe.clear_last_message()
		return None


def _load(stage, work_order):
	if not stage.needs_workstation:
		return []
	marked = set(requirements.blanks(stage.parent, frappe.db.get_value("Work Order", work_order, "bom_no")))
	unit = frappe._dict({"route": stage.parent, "work_order": work_order})
	return [
		{"item_code": row.item_code, "qty": flt(row.qty, 6), "uom": row.uom}
		for row in requirements.required(unit, stage.idx)
		if row.item_code not in marked
	]


def _workstation(code):
	code = (code or "").strip()
	if not code:
		return None
	name = (frappe.db.exists("Workstation", code) and code) or frappe.db.get_value(
		"Workstation", {"barcode": code}, "name"
	)
	if not name:
		frappe.throw(_("{0} is not a machine").format(code))
	return name


@frappe.whitelist()
def workstations(workplace: str):
	_check_workplace(workplace, _employee().name)
	return frappe.get_all("Workstation", filters={"disabled": 0}, pluck="name", order_by="name")


def _stage_info(unit, row):
	stage = routes.stage(unit.route, row.stage_no)
	inspection = row.quality_inspection and frappe.db.get_value(
		"Quality Inspection", row.quality_inspection, ["name", "status"], as_dict=True
	)
	return {
		"row": row.name,
		"stage_no": row.stage_no,
		"stage_name": stage.stage_name,
		"operation": stage.operation,
		"attempt": row.attempt,
		"workplace": row.workplace,
		"employee": row.employee,
		"employee_name": row.employee_name,
		"started_on": row.started_on,
		"inspection_required": row.inspection_required,
		"inspection": stage.inspection,
		"workstation": row.workstation,
		"instructions": stage.instructions,
		"readings": measure.template_readings(stage.inspection_template) if row.inspection_required else [],
		"can_repair": bool(stage.allow_repair),
		"repair_reasons": repair_reasons.for_operation(row.operation),
		"can_cancel": bool(stage.allow_cancel),
		"buttons": buttons.view(unit, stage),
		"part_choices": nonconforming.stage_items(unit),
		"missing_parts": parts.missing(unit, stage),
		"parts": _parts_here(unit, stage),
		"quality_inspection": inspection,
		"requirements": requirements.progress(unit, row.stage_no),
		"installed": [
			{
				"row": c.name,
				"item_code": c.item_code,
				"serial_no": c.serial_no,
				"batch_no": c.batch_no,
				"qty": c.qty,
				"uom": c.uom,
				"removable": bool(c.warehouse and c.source_warehouse),
			}
			for c in unit.components
			if c.stage_no == row.stage_no
		],
	}


def _parts_here(unit, stage):
	here = {row.branch_name for row in routes.joining(unit.route, stage.operation, routes.unit_bom(unit))}
	return frappe.get_all(
		"Production Unit",
		filters={"merged_into": unit.name, "branch": ("in", list(here) or [""])},
		fields=["name", "branch"],
	)


def _due(unit, workplace):
	if not unit.route or not unit.next_stage or unit.status in engine.CLOSED:
		return None
	stage = routes.stage(unit.route, unit.next_stage)
	return {
		"stage_no": unit.next_stage,
		"stage_name": stage.stage_name,
		"here": bool(workplace) and routes._serves(workplace, stage.operation),
		"machine": stage.needs_workstation,
		"load": _load(stage, unit.work_order),
	}


def _undo(unit, workplace):
	row = workplace and engine.undoable(unit, workplace)
	return row and row.stage_name


def card(unit_name, workplace=None):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	return {
		"name": unit.name,
		"status": unit.status,
		"status_label": _(unit.status, context="Production Unit"),
		"item_code": unit.item_code,
		"item_name": unit.item_code and frappe.get_cached_value("Item", unit.item_code, "item_name"),
		"serial_no": unit.serial_no,
		"work_order": unit.work_order,
		"route": unit.route,
		"branch": unit.branch,
		"merged_into": unit.merged_into,
		"was_repaired": unit.was_repaired,
		"repair_note": unit.repair_note,
		"due": _due(unit, workplace),
		"open": _stage_info(unit, row) if row else None,
		"undo": _undo(unit, workplace),
		"open_here": bool(row) and row.workplace == workplace,
		"history": [
			{
				"stage_no": r.stage_no,
				"stage_name": r.stage_name,
				"attempt": r.attempt,
				"result": r.result,
				"result_label": _(r.result, context="Production Unit Stage") if r.result else "",
				"employee": r.employee,
				"employee_name": r.employee_name,
				"started_by_name": r.started_by_name,
				"workplace": r.workplace,
				"finished_on": r.finished_on,
				"reason": r.reason,
				"quality_inspection": r.quality_inspection,
			}
			for r in reversed(unit.stages[-HISTORY:])
			if r.finished_on
		],
		"notes": engine.notes(unit),
	}


def _guard(unit_name, workplace):
	employee = _employee()
	_check_workplace(workplace, employee.name)
	row = engine.open_row(frappe.get_doc("Production Unit", unit_name))
	if row and row.workplace != workplace:
		frappe.throw(_("Unit {0} is in progress on workplace {1}").format(unit_name, row.workplace))
	return employee


def _with_notes(unit, workplace):
	result = card(unit.name, workplace)
	result["notes"] = engine.notes(unit)
	return result


@frappe.whitelist()
def lookup(code: str, workplace: str | None = None):
	unit = resolve_unit(code)
	if workplace:
		_check_workplace(workplace, _employee().name)
	else:
		frappe.has_permission("Production Unit", "read", unit, throw=True)
	return card(unit, workplace)


@frappe.whitelist()
def begin(
	code: str,
	workplace: str,
	work_order: str | None = None,
	workstation: str | None = None,
	components: str | list | None = None,
):
	unit_name = resolve_unit(code)
	employee = _guard(unit_name, workplace)
	engine.open_shift(employee.name, workplace)
	free = frappe.db.get_value("Production Unit", unit_name, "status") == "Free"
	if free and not work_order:
		frappe.throw(_("Unit {0} is new: choose a Work Order to start it").format(unit_name))
	if free or not engine.open_on_workplace(unit_name, workplace):
		flow_components.start(
			unit_name,
			workplace,
			employee.name,
			work_order,
			_workstation(workstation),
			[c for c in _parsed(components, []) if (c or "").strip()],
		)
	return card(unit_name, workplace)


@frappe.whitelist()
def new_unit(
	work_order: str, workplace: str, workstation: str | None = None, components: str | list | None = None
):
	_check_workplace(workplace, _employee().name)
	unit = frappe.get_doc({"doctype": "Production Unit", "status": "Free"}).insert(ignore_permissions=True)
	return begin(unit.name, workplace, work_order, workstation, components)


@frappe.whitelist()
def bind(unit: str, code: str, workplace: str, qty: str | float | None = None):
	_guard(unit, workplace)
	return card(flow_components.bind(unit, code, flt(qty) or None).name, workplace)


@frappe.whitelist()
def unbind(unit: str, component_row: str, workplace: str):
	_guard(unit, workplace)
	return card(flow_components.unbind(unit, component_row).name, workplace)


@frappe.whitelist()
def take_out(unit: str, part: str, workplace: str):
	_guard(unit, workplace)
	return card(flow_components.take_out(unit, part).name, workplace)


def _parsed(value, default):
	if isinstance(value, str):
		return json.loads(value or "null") or default
	return value or default


@frappe.whitelist()
def measure_stage(unit: str, workplace: str, values: str | dict, files: str | list | None = None):
	employee = _guard(unit, workplace)
	measure.record_result(
		unit,
		_parsed(values, {}),
		source="Manual",
		workplace=workplace,
		employee=employee.name,
		files=_parsed(files, []),
	)
	return card(unit, workplace)


@frappe.whitelist()
def finish(
	unit: str,
	workplace: str,
	result: str,
	repair_reason: str | None = None,
	comment: str | None = None,
):
	employee = _guard(unit, workplace)
	engine.open_shift(employee.name, workplace)
	if result == "Repair" and not (repair_reason or (comment or "").strip()):
		frappe.throw(_("Choose the reason or write a comment"))
	done = engine.finish_stage(
		unit,
		result,
		reason=(comment or "").strip() or None,
		employee=employee.name,
		repair_reason=repair_reason or None,
	)
	return _with_notes(done, workplace)


def _scanned(code):
	from erpnext.devices.doctype.scanner.scanner_api import _resolve_scan

	code = (code or "").strip()
	if not code:
		return None
	scan_type, extra = _resolve_scan(code)
	return frappe._dict(scan_type=scan_type, doc=extra.get("doc"))


@frappe.whitelist(methods=["POST"])
def press(
	unit: str,
	workplace: str,
	button: str,
	qty: str | float | None = None,
	part: str | None = None,
	reason: str | None = None,
	comment: str | None = None,
):
	employee = _guard(unit, workplace)
	engine.open_shift(employee.name, workplace)
	done = engine.press_button(
		unit,
		button,
		{
			"qty": None if qty in (None, "") else flt(qty),
			"part": _scanned(part),
			"reason": reason or None,
			"comment": (comment or "").strip() or None,
		},
		employee=employee.name,
		workplace=workplace,
	)
	return _with_notes(done, workplace)


@frappe.whitelist()
def cancel(unit: str, workplace: str):
	_guard(unit, workplace)
	return card(engine.cancel_stage(unit).name, workplace)


@frappe.whitelist(methods=["POST"])
def reopen(unit: str, workplace: str):
	_guard(unit, workplace)
	return card(engine.reopen_stage(unit, workplace).name, workplace)


@frappe.whitelist()
def end_shift():
	shift = engine.close_shift(_employee().name)
	return shift and {
		"name": shift.name,
		"units": shift.units,
		"passed": shift.passed,
		"repaired": shift.repaired,
	}


@frappe.whitelist()
def recent(workplace: str):
	_check_workplace(workplace, _employee().name)
	rows = frappe.get_all(
		"Production Unit Stage",
		filters={"parenttype": "Production Unit", "workplace": workplace, "finished_on": ("is", "not set")},
		fields=["parent", "workstation", "stage_name"],
		order_by="started_on asc",
	)
	return [{"name": row.parent, "note": row.workstation or row.stage_name} for row in rows]
