import frappe
from frappe import _

from erpnext.manufacturing.flow import (
	buttons,
	checklist,
	counted,
	engine,
	parts,
	post_checklist,
	printing,
	requirements,
	routes,
	scanner,
	stage_steps,
)


def _measurement(row):
	if row.quality_inspection:
		status = frappe.db.get_value("Quality Inspection", row.quality_inspection, "status")
		return _("Measurement failed: send the unit to repair") if status == "Rejected" else None
	return _("Record the measurement") if row.inspection_required else None


def _checklist(ticks):
	if not ticks or not ticks["enforced"]:
		return None
	left = sum(1 for step in ticks["steps"] if step["required"] and not step["done"])
	return _("Tick the checklist: {0} left").format(left) if left else None


def _todo(unit, row, stage):
	short = requirements.missing(unit, row.stage_no)
	absent = parts.missing(unit, stage)
	few = counted.short(unit, stage)
	found = [
		_("Install: {0}").format(scanner._missing_text(short)) if short else None,
		_("Scan the parts first: {0}").format(", ".join(absent)) if absent else None,
		_("Not enough ready parts. {0}").format("; ".join(few)) if few else None,
		_checklist(checklist.view(unit)),
		_measurement(row),
	]
	return [line for line in found if line]


def _then(unit, row):
	upcoming = routes.following(unit, row.stage_no)
	if upcoming:
		return _("Next: {0}").format(upcoming.stage_name)
	return _("Next: the part is ready to join") if unit.branch else _("Next: the unit is finished")


def of_stage(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	if not row:
		return None
	path = [stage.idx for stage in routes.unit_path(unit)]
	stage = routes.stage(unit.route, row.stage_no)
	todo = _todo(unit, row, stage)
	return {
		"title": row.stage_name,
		"position": _("Stage {0} of {1}").format(path.index(row.stage_no) + 1, len(path))
		if row.stage_no in path
		else None,
		"todo": todo or [_("Everything is done: press «Stage passed»")],
		"ready": int(not todo),
		"steps": stage_steps.of_open_stage(unit, row, stage),
		"then": _then(unit, row),
	}


def _loading(session, unit):
	context = session.context
	try:
		stage, steps = stage_steps.of_loading(
			unit, session.workplace, context.get("work_order"), context.get("codes") or []
		)
	except frappe.ValidationError:
		frappe.clear_last_message()
		return None
	waiting = [step["text"] for step in steps if not step["done"]]
	return {"title": stage.stage_name, "todo": waiting[:1], "ready": 0, "steps": steps}


def _on_machines(running):
	return [
		*(
			_("Machine {0} is working on {1}: when it has finished, scan {1}").format(
				row.workstation, row.unit
			)
			for row in running
		),
		_("Or load the next unit: scan it"),
	]


def _waiting(session):
	running = engine.on_machines(session.workplace) if session.workplace else []
	if running:
		return {"title": _("Scan a unit"), "todo": _on_machines(running), "ready": 0, "steps": []}
	steps = stage_steps.of_new_unit(session.workplace, session.context.get("work_order"))
	return {
		"title": _("Scan a unit"),
		"todo": [],
		"ready": 0,
		"steps": steps if len(steps) > 1 else [],
	}


def _labels(waiting):
	names = ", ".join(row.reference_name for row in waiting)
	return {"title": _("Scan the printed label: {0}").format(names), "todo": [], "ready": 0, "steps": []}


def of_session(session):
	labels = printing.unconfirmed(session.workplace)
	if labels:
		return _labels(labels)
	state = session.state or scanner.IDLE
	unit = session.context.get("unit")
	if state == scanner.IDLE:
		job = counted.in_session(session)[1]
		found = counted.next_step(job) if job else _waiting(session)
		line = _checklist(post_checklist.in_session(session))
		return {**found, "todo": [line, *found["todo"]]} if line else found
	if state == scanner.MACHINE and unit and frappe.db.exists("Production Unit", unit):
		return _loading(session, unit)
	if state == scanner.IN_STAGE and unit and frappe.db.exists("Production Unit", unit):
		return of_stage(unit)
	button = buttons.in_session(session.context) if state == buttons.STATE else None
	return {"title": button.name, "todo": [buttons.prompt(button)], "ready": 0} if button else None
