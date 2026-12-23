import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import (
	active_order,
	blank_post,
	breaks,
	components,
	engine,
	nonconforming,
	parts,
	requirements,
	routes,
)

IDLE = "idle"
IN_STAGE = "in_stage"
MACHINE = "machine"
BROKEN = "break"
NONCONFORM = nonconforming.STATE
REPAIRING = "repair"

DONE = "CMD-PU-DONE"
REPAIR = "CMD-PU-REPAIR"
BREAK = "CMD-PU-BREAK"
CANCEL = "CMD-PU-CANCEL"
END_SHIFT = "CMD-PU-END-SHIFT"
UNFIT = "CMD-PU-UNFIT"

RESULTS = {DONE: "Passed", REPAIR: "Repair"}

COMMANDS = {
	DONE: ("Етап пройдено", "Етап виробу: виріб пройшов етап"),
	REPAIR: (
		"Відправити в ремонт",
		"Етап виробу: виріб у ремонт з причиною, рішення ставиться на картці виробу",
	),
	BREAK: ("Обрив", "Етап виробу: обрив волокна, залишок повертається на бобіну"),
	CANCEL: ("Скасувати етап виробу", "Етап виробу: скасувати етап у роботі"),
	END_SHIFT: ("Завершити зміну виробів", "Етап виробу: закрити зміну працівника"),
	UNFIT: ("Непридатна деталь", "Етап виробу: списати некондиційну деталь понад норму"),
}

COMPONENT_SCANS = ("serial_no", "batch", "item")


def _reply(message, prompt=None, unit=None):
	return {
		"message": message,
		"prompt": prompt,
		**({"target_doctype": "Production Unit", "target_document": unit} if unit else {}),
	}


def _go(e, state, **context):
	e.state.set(state, {"work_order": e.state.context.get("work_order"), **context})


def _command(e):
	return e.scan_type == "command" and e.doc.barcode_id


def _unit_of(e):
	if e.scan_type == "production_unit":
		return e.doc.name
	if e.scan_type == "serial_no" and e.doc.get("production_unit"):
		return e.doc.production_unit
	return None


def _is_component(e, unit):
	other = _unit_of(e)
	if other and other != unit:
		return (
			e.scan_type in COMPONENT_SCANS
			or bool(components.repair_unit(other))
			or bool(parts.ready_unit(other))
		)
	return e.scan_type in COMPONENT_SCANS and not other


def _employee(e):
	if not e.scanner.employee:
		frappe.throw(_("Scan your employee badge first"))
	return e.scanner.employee


def _login(e):
	if not e.workplace:
		frappe.throw(_("No workplace selected"))
	e.set_employee(e.doc.name)
	engine.open_shift(e.doc.name, e.workplace.name)
	return _reply(_("Shift started: {0}").format(e.doc.employee_name), _("Scan a unit"))


def _end_shift(e):
	shift = engine.close_shift(_employee(e))
	e.state.clear()
	if not shift:
		return _reply(_("No open shift"))
	return _reply(
		_("Shift closed: {0} units, {1} passed, {2} sent to repair").format(
			shift.units, shift.passed, shift.repaired
		)
	)


def _still_needed(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	short = requirements.missing(unit, row.stage_no) if row else []
	absent = _missing_parts(unit, row)
	return (
		_("Install: {0}").format(_missing_text(short))
		if short
		else _("Scan the parts first: {0}").format(", ".join(absent))
		if absent
		else _("Finish the stage or send the unit to repair")
	)


def _missing_parts(unit, row):
	return parts.missing(unit, routes.stage(unit.route, row.stage_no)) if row else []


def _order(e, unit_name):
	chosen = e.state.context.get("work_order")
	if frappe.db.get_value("Production Unit", unit_name, "status") != "Free":
		return chosen
	return active_order.resolve(e.workplace.name, chosen, unit_name)


def _start(e, unit_name, workstation=None, codes=()):
	return components.start(
		unit_name, e.workplace.name, _employee(e), _order(e, unit_name), workstation, codes
	)


def _needs_machine(e, unit_name):
	return engine.stage_here(unit_name, e.workplace.name, _order(e, unit_name)).needs_workstation


def _busy(workstation, unit_name):
	others = [name for name in engine.running_on(workstation) if name != unit_name] if workstation else []
	return _("Not finished yet on machine {0}: {1}").format(workstation, ", ".join(others)) if others else ""


def _running(e, unit, workstation):
	if _missing_parts(unit, engine.open_row(unit)):
		return _started(e, unit, workstation)
	_go(e, IDLE)
	return {**_start_reply(unit, workstation), "prompt": _("Scan a unit")}


def _started(e, unit, workstation=None):
	_go(e, IN_STAGE, unit=unit.name)
	return _start_reply(unit, workstation)


def _start_reply(unit, workstation):
	row = engine.open_row(unit)
	return _reply(
		"\n".join(
			part
			for part in [
				row.stage_name,
				_("Started: {0}").format(unit.name),
				_("Machine: {0}").format(workstation) if workstation else "",
				_busy(workstation, unit.name),
				_("Inspection required") if row.inspection_required else "",
				_("Unit was under repair") if unit.was_repaired else "",
				_("Contains components returned from reject")
				if any(c.from_rejected for c in unit.components)
				else "",
			]
			if part
		),
		_still_needed(unit.name),
		unit.name,
	)


def _next_stage(unit):
	return routes.stage(unit.route, unit.next_stage) if unit.route and unit.next_stage else None


def _next_text(unit):
	upcoming = _next_stage(unit)
	return _("Next: {0}").format(upcoming.stage_name) if upcoming else ""


def _already_done(e, unit):
	row = engine.undoable(unit, e.workplace.name)
	upcoming = _next_stage(unit)
	if not row or (upcoming and routes._serves(e.workplace.name, upcoming.operation)):
		return None
	_go(e, IDLE, last=unit.name)
	return _reply(
		"\n".join(part for part in [_("Done: {0}").format(row.stage_name), _next_text(unit)] if part),
		_("Scan a unit, or Cancel to reopen the stage"),
		unit.name,
	)


def _reopen(e, unit_name):
	return _started(e, engine.reopen_stage(unit_name, e.workplace.name))


def _take_unit(e, unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	open_here = engine.open_on_workplace(unit_name, e.workplace.name)
	if open_here:
		return _started(e, unit, open_here.workstation)
	done = _already_done(e, unit)
	if done:
		return done
	if _needs_machine(e, unit_name):
		return _loading(e, unit_name, [])
	return _started(e, _start(e, unit_name))


def _missing_text(rows):
	return ", ".join(f"{r['item_code']} {r['installed']:g}/{r['required']:g}" for r in rows)


def _just_loaded(loaded, codes):
	latest = codes[-1] if codes else None
	mine = [c for c in loaded if latest in (c.get("serial_no"), c.get("batch_no"), c["item_code"])]
	return mine or loaded


def _loading(e, unit_name, codes):
	plan = components.ahead(unit_name, e.workplace.name, _order(e, unit_name), codes)
	_go(e, MACHINE, unit=unit_name, codes=codes)
	intro = (
		[]
		if codes
		else [
			engine.stage_here(unit_name, e.workplace.name, _order(e, unit_name)).stage_name,
			_("Unit {0}: this stage runs on a machine").format(unit_name),
		]
	)
	return _reply(
		"\n".join(
			part
			for part in [
				*intro,
				*(
					_("Loaded {0} {1}").format(
						c["item_code"], c.get("serial_no") or c.get("batch_no") or f"× {c['qty']:g}"
					)
					for c in _just_loaded(plan["components"], codes)
				),
				_("Contains components returned from reject")
				if any(c.get("from_rejected") for c in plan["components"])
				else "",
			]
			if part
		),
		_("Load before the machine: {0}").format(_missing_text(plan["short"]))
		if plan["short"]
		else _("Scan the machine"),
		unit_name,
	)


def machine(e):
	unit = e.state.context.get("unit")
	codes = e.state.context.get("codes") or []
	if _command(e) == CANCEL:
		_go(e, IDLE)
		return _reply(_("Cancelled"), _("Scan a unit"))
	if _is_component(e, unit):
		return _loading(e, unit, [*codes, e.doc.name])
	if e.scan_type != "workstation":
		frappe.throw(_("Scan the machine"))
	return _running(e, _start(e, unit, e.doc.name, codes), e.doc.name)


def idle(e):
	command = _command(e)
	if e.scan_type == "employee":
		return _login(e)
	if command == END_SHIFT:
		return _end_shift(e)
	last = e.state.context.get("last")
	if command == CANCEL and last:
		return _reopen(e, last)
	if command in (blank_post.OK, blank_post.BAD):
		return _blank(e, command)
	unit = _unit_of(e)
	if unit:
		return _take_unit(e, unit)
	frappe.throw(_("Scan a unit"))


def _blank(e, command):
	workplace = e.workplace and e.workplace.name
	employee = _employee(e)
	chosen = e.state.context.get("base_item")
	if command == blank_post.BAD:
		item, entry = blank_post.reject(workplace, chosen, employee)
		_go(e, IDLE, base_item=chosen)
		return _reply(_("Blank {0} written off: {1}").format(item, entry), _("Take the next blank"))
	unit, item, notes = blank_post.accept(workplace, chosen, employee)
	_go(e, IDLE, base_item=chosen)
	return _reply(
		"\n".join([_("Unit {0} is marked as {1}").format(unit, item), *notes]),
		_("Stick the label and take the next blank"),
		unit,
	)


def _install(e, unit):
	done = components.bind(unit, e.doc.name)
	if e.scan_type == "production_unit" and e.doc.name in parts.of(unit):
		return _reply(_("Part installed: {0}").format(e.doc.name), _still_needed(unit), unit)
	added = done.components[-1]
	return _reply(
		_("Installed {0} {1}").format(
			added.item_code, added.serial_no or added.batch_no or f"× {added.qty:g}"
		),
		_still_needed(unit),
		unit,
	)


def _finish(e, unit, result, length=None, reason=None, repair_reason=None):
	done = engine.finish_stage(
		unit, result, reason=reason, employee=_employee(e), length=length, repair_reason=repair_reason
	)
	_go(e, IDLE, last=unit)
	return _reply(
		"\n".join(
			part
			for part in [
				f"{unit}: {_(done.status, context='Production Unit')}",
				_next_text(done) if done.status != "Under Repair" else "",
				*engine.notes(done),
			]
			if part
		),
		_("Scan a unit"),
		unit,
	)


def _measure(e, unit):
	from erpnext.manufacturing.flow import measure

	readings = measure.readings_of(e.state.context)
	if not readings:
		return None
	result = measure.record_result(
		unit, readings, source="Scanner", workplace=e.workplace.name, employee=_employee(e)
	)
	e.state.set(IN_STAGE, measure.without_readings(e.state.context))
	if result["status"] != "Rejected":
		return None
	return _reply(
		"\n".join(
			[
				_("Measurement failed: {0}").format(result["quality_inspection"]),
				*(
					f"{r['specification']}: {r['value']}"
					for r in result["readings"]
					if r["status"] == "Rejected"
				),
			]
		),
		_("Send the unit to repair"),
		unit,
	)


def in_stage(e):
	command = _command(e)
	unit = e.state.context.get("unit")
	if command == CANCEL:
		engine.cancel_stage(unit)
		_go(e, IDLE, last=unit)
		return _reply(_("Stage cancelled: {0}").format(unit), _("Scan a unit"), unit)
	if _is_component(e, unit):
		return _install(e, unit)
	if _unit_of(e):
		return _take_unit(e, _unit_of(e))
	if command == END_SHIFT:
		return _end_shift(e)
	if command == BREAK:
		return _break(e, unit)
	if command == UNFIT:
		_open_stage_button(unit, "allow_unfit")
		_go(e, NONCONFORM, unit=unit, unfit_qty=1)
		return _reply(
			_("Unit {0}: which part is unfit?").format(unit), _("Scan or choose the unfit part"), unit
		)
	if command == REPAIR:
		_open_stage_button(unit, "allow_repair")
		_go(e, REPAIRING, unit=unit)
		return _reply(
			_("Unit {0}: why does it go to repair?").format(unit),
			_("Choose the reason or write a comment, then press «Send to repair»"),
			unit,
		)
	if command not in RESULTS:
		frappe.throw(_still_needed(unit))
	failed = command == DONE and _measure(e, unit)
	if failed:
		return failed
	return _finish(e, unit, RESULTS[command])


def _open_stage_button(unit_name, flag):
	unit = frappe.get_doc("Production Unit", unit_name)
	engine.check_button(routes.stage(unit.route, engine.open_row(unit).stage_no), flag)


def _break(e, unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	length = engine.break_length(unit, row)
	if not engine.break_stage(unit, row):
		frappe.throw(_("A break cannot be recorded on stage {0}").format(row.stage_name))
	if length is not None:
		preview = engine.break_preview(unit, row, length)
		_go(e, BROKEN, unit=unit_name, break_qty=length)
		return _reply(preview, _("Confirm with Done or press Cancel"), unit_name)
	_go(e, BROKEN, unit=unit_name)
	return _reply(
		_("Unit {0}: nothing measured how much material is left").format(unit_name),
		_("Enter how much {0} is left on the unit and finish").format(breaks.uom(unit)),
		unit_name,
	)


def broken(e):
	command = _command(e)
	unit = e.state.context.get("unit")
	if command == CANCEL:
		return _started(e, frappe.get_doc("Production Unit", unit))
	length = e.state.context.get("break_qty")
	if command != DONE or length in (None, ""):
		frappe.throw(
			_("Enter how much {0} is left on the unit and finish").format(
				breaks.uom(frappe.get_doc("Production Unit", unit))
			)
		)
	return _finish(e, unit, "Break", length)


def repairing(e):
	command = _command(e)
	unit = e.state.context.get("unit")
	if command == CANCEL:
		return _started(e, frappe.get_doc("Production Unit", unit))
	reason = e.state.context.get("repair_reason")
	comment = (e.state.context.get("repair_comment") or "").strip()
	if command != REPAIR or not (reason or comment):
		frappe.throw(_("Choose the reason or write a comment, then press «Send to repair»"))
	return _finish(e, unit, "Repair", reason=comment or None, repair_reason=reason)


def nonconform(e):
	unit = e.state.context.get("unit")
	if _command(e) == CANCEL:
		return _started(e, frappe.get_doc("Production Unit", unit))
	if e.scan_type not in COMPONENT_SCANS:
		frappe.throw(_("Scan or choose the unfit part"))
	row = nonconforming.write_off(
		unit, e.scan_type, e.doc, e.state.context.get("unfit_qty"), _employee(e), e.workplace.name
	)
	_go(e, IN_STAGE, unit=unit)
	return _reply(
		_("Written off as unfit: {0} {1}").format(
			row.item_code,
			row.serial_no or " ".join(part for part in [row.batch_no, f"× {flt(row.qty):g}"] if part),
		),
		_still_needed(unit),
		unit,
	)


HANDLERS = {
	IDLE: idle,
	IN_STAGE: in_stage,
	MACHINE: machine,
	BROKEN: broken,
	NONCONFORM: nonconform,
	REPAIRING: repairing,
}


def on_scan(e, state):
	if e.scan_type == "employee" and state != IDLE:
		return _login(e)
	return HANDLERS[state](e)


def on_measurement(e):
	from erpnext.manufacturing.flow.measure import record_device_result

	handled = next(
		(
			part
			for part in (frappe.get_attr(path)(e) for path in frappe.get_hooks("flow_measurement_handlers"))
			if part
		),
		None,
	)
	if handled:
		return handled
	payload = e.get("payload")
	unit = e.state.context.get("unit") or (
		e.get("serial_no") and frappe.db.get_value("Serial No", e.get("serial_no"), "production_unit")
	)
	if not unit or not isinstance(payload, dict):
		return {"status": "skipped", "reason": "unknown_unit"}
	adapter = payload.get("adapter") or "values"
	return record_device_result(
		unit,
		adapter,
		payload.get("values") or payload,
		workplace=e.workplace.name,
		employee=e.scanner.employee,
	)
