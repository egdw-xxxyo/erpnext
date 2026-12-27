import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import (
	actions,
	active_order,
	blank_post,
	buttons,
	components,
	counted,
	engine,
	parts,
	printing,
	requirements,
	routes,
)

IDLE = "idle"
IN_STAGE = "in_stage"
MACHINE = "machine"
REPAIRING = "repair"

DONE = "CMD-PU-DONE"
REPAIR = "CMD-PU-REPAIR"
CANCEL = "CMD-PU-CANCEL"
END_SHIFT = "CMD-PU-END-SHIFT"

RESULTS = {DONE: "Passed", REPAIR: "Repair"}

COMMANDS = {
	DONE: ("Етап пройдено", "Етап виробу: виріб пройшов етап"),
	REPAIR: (
		"Відправити в ремонт",
		"Етап виробу: виріб у ремонт з причиною, рішення ставиться на картці виробу",
	),
	CANCEL: ("Скасувати етап виробу", "Етап виробу: скасувати етап у роботі"),
	END_SHIFT: ("Завершити зміну виробів", "Етап виробу: закрити зміну працівника"),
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
	if command in counted.COMMANDS:
		return _count(e, command)
	unit = _unit_of(e)
	if unit:
		return _take_unit(e, unit)
	frappe.throw(_("Scan a unit"))


def _count(e, command):
	context = e.state.context
	if command == counted.UNDO:
		done = counted.undo(e.workplace.name)
		text = _("Record cancelled: {0}, {1} pcs").format(done.stage_name, done.qty)
	else:
		done, notes = counted.record(
			e.workplace.name,
			_employee(e),
			context.get(counted.QTY),
			context.get(counted.REJECTED),
			context.get("work_order"),
			context.get(counted.OPERATION),
		)
		text = "\n".join([_("{0}: {1} pcs recorded").format(done.stage_name, done.qty), *notes])
	_go(e, IDLE, **{counted.OPERATION: context.get(counted.OPERATION)})
	return _reply(text, _("Enter how many are done"))


def _blank(e, command):
	workplace = e.workplace and e.workplace.name
	employee = _employee(e)
	chosen = e.state.context.get("base_item")
	if command == blank_post.BAD:
		item, entry, notes = blank_post.reject(workplace, chosen, employee)
		_go(e, IDLE, base_item=chosen)
		return _reply(
			"\n".join([_("Blank {0} written off: {1}").format(item, entry), *notes]),
			_("Take the next blank"),
		)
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


def _finish(e, unit, result, reason=None, repair_reason=None):
	done = engine.finish_stage(
		unit, result, reason=reason, employee=_employee(e), repair_reason=repair_reason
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
	button = buttons.by_command(command)
	if button:
		return _press(e, unit, button)
	if command == REPAIR:
		_open_stage_button(unit, "allow_repair")
		if _repair_choice(e) != (None, None):
			return _repair(e, unit)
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


def _press(e, unit_name, button):
	unit = frappe.get_doc("Production Unit", unit_name)
	stage = routes.stage(unit.route, engine.open_row(unit).stage_no)
	buttons.of_stage(stage, button.name)
	if not button.asks:
		return _pressed(e, unit_name, button)
	qty = buttons.suggested(unit, stage, button)
	_go(
		e,
		buttons.STATE,
		unit=unit_name,
		button=button.name,
		**({buttons.QTY_FIELD: qty} if qty is not None else {}),
	)
	return _reply(
		"\n".join([f"{unit_name}: {button.name}", *_preview(unit, stage, button, qty)]),
		buttons.prompt(button),
		unit_name,
	)


def _preview(unit, stage, button, qty):
	if button.asks != buttons.QUANTITY or qty is None:
		return []
	return actions.preview(unit, stage, button.name, frappe._dict(qty=qty))


def _pressed(e, unit, button, part=None):
	done = engine.press_button(
		unit,
		button.name,
		buttons.answered(e.state.context, part),
		employee=_employee(e),
		workplace=e.workplace.name,
	)
	repair = button.outcome == buttons.TO_REPAIR
	_go(e, IDLE, last=unit) if repair else _go(e, IN_STAGE, unit=unit)
	status = _(done.status, context="Production Unit") if repair else button.name
	return _reply(
		"\n".join([f"{unit}: {status}", *engine.notes(done)]),
		_("Scan a unit") if repair else _still_needed(unit),
		unit,
	)


def answering(e):
	unit = e.state.context.get("unit")
	button = buttons.in_session(e.state.context)
	command = _command(e)
	if command == CANCEL or not button:
		return _started(e, frappe.get_doc("Production Unit", unit))
	if button.asks == buttons.PART and e.scan_type in COMPONENT_SCANS:
		return _pressed(e, unit, button, frappe._dict(scan_type=e.scan_type, doc=e.doc))
	if button.asks == buttons.PART or command != DONE:
		frappe.throw(buttons.prompt(button))
	return _pressed(e, unit, button)


def repairing(e):
	command = _command(e)
	unit = e.state.context.get("unit")
	if command == CANCEL:
		return _started(e, frappe.get_doc("Production Unit", unit))
	if command != REPAIR or _repair_choice(e) == (None, None):
		frappe.throw(_("Choose the reason or write a comment, then press «Send to repair»"))
	return _repair(e, unit)


def _repair_choice(e):
	context = e.state.context
	return context.get("repair_reason") or None, (context.get("repair_comment") or "").strip() or None


def _repair(e, unit):
	reason, comment = _repair_choice(e)
	return _finish(e, unit, "Repair", reason=comment, repair_reason=reason)


HANDLERS = {
	IDLE: idle,
	IN_STAGE: in_stage,
	MACHINE: machine,
	buttons.STATE: answering,
	REPAIRING: repairing,
}


def _confirm_label(e, waiting):
	name = printing.confirm(e, _unit_of(e), waiting)
	if name:
		left = [row.reference_name for row in waiting if row.reference_name != name]
		return _reply(
			_("The label is right: {0}").format(name),
			_("Scan the printed label: {0}").format(", ".join(left)) if left else _("Go on"),
		)
	if e.scan_type == "employee" or _command(e) == END_SHIFT:
		return None
	frappe.throw(
		_("Bring the label from printer {0} and scan it first: {1}").format(
			waiting[0].label_printer, ", ".join(row.reference_name for row in waiting)
		)
	)


def on_scan(e, state):
	waiting = printing.unconfirmed(e.workplace and e.workplace.name)
	confirmed = _confirm_label(e, waiting) if waiting else None
	if confirmed:
		return confirmed
	if e.scan_type == "employee" and state != IDLE:
		return _login(e)
	fallback = in_stage if e.state.context.get("unit") else idle
	return HANDLERS.get(state, fallback)(e)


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
