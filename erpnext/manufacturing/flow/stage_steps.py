import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import (
	active_order,
	checklist,
	components,
	counted,
	engine,
	parts,
	requirements,
	routes,
)


def _step(text, done=False):
	return {"text": text, "done": int(bool(done))}


def uom_text(uom):
	whole = frappe.get_cached_value("UOM", uom, "must_be_whole_number") if uom else True
	return "" if whole else f" {_(uom)}"


def scan_text(row, amount):
	name = f"{row['item_name'] or row['item_code']} ({row['item_code']})"
	if row["has_serial_no"]:
		text = _("Scan the serial number: {0}").format(name)
	elif row.get("each"):
		text = _("Scan each piece: {0}").format(name)
	elif row["has_batch_no"]:
		text = _("Scan the batch: {0}").format(name)
	else:
		text = _("Scan the item: {0}").format(name)
	if flt(row["required"]) == 1 and row["has_serial_no"]:
		return text
	return f"{text} · {amount}"


def _progress_text(row):
	return scan_text(row, f"{row['installed']:g}/{row['required']:g}{uom_text(row['uom'])}")


def _materials(rows):
	return [_step(_progress_text(row), row["installed"] >= row["required"]) for row in rows]


def machine(stage, loaded, waits_for_parts):
	if not stage.needs_workstation:
		return []
	return [
		_step(_("Scan the machine"), loaded),
		*(
			[]
			if waits_for_parts
			else [_step(_("When the machine has finished, scan the unit again"), loaded)]
		),
	]


def _parts(unit, stage):
	joining = routes.joining(unit.route, stage.operation, routes.unit_bom(unit))
	absent = parts.missing(unit, stage) if joining else []
	return [
		_step(_("Scan the finished part: {0}").format(row.branch_name), row.branch_name not in absent)
		for row in joining
	]


def _counted(unit, stage):
	return [
		_step(
			_("Take ready parts: {0} × {1} (ready {2})").format(row.branch, row.per, row.ready),
			row.ready >= row.per,
		)
		for row in counted.waiting(unit, stage)
	]


def _checklist(unit):
	ticks = checklist.view(unit)
	if not ticks or not ticks["enforced"]:
		return []
	required = [step for step in ticks["steps"] if step["required"]]
	done = sum(step["done"] for step in required)
	text = _("Tick the checklist: {0} of {1}").format(done, len(required))
	return [_step(text, ticks["complete"])] if required else []


def measurement(row, stage):
	if not row.inspection_required:
		return []
	status = row.quality_inspection and frappe.db.get_value(
		"Quality Inspection", row.quality_inspection, "status"
	)
	if status == "Rejected":
		return [_step(_("Measurement failed: send the unit to repair"))]
	text = (
		_("Take the measurement with the device")
		if stage.inspection == "Device"
		else _("Enter the measurement")
	)
	return [_step(text, status)]


def finish(row, stage):
	closes_itself = row.inspection_required and stage.inspection == "Device" and stage.auto_pass
	return [] if closes_itself else [_step(_("Press «Stage passed»"))]


def of_open_stage(unit, row, stage):
	joining = _parts(unit, stage)
	return [
		_step(_("Scan a unit"), True),
		*_materials(requirements.progress(unit, row.stage_no)),
		*machine(stage, True, any(not step["done"] for step in joining)),
		*joining,
		*_counted(unit, stage),
		*_checklist(unit),
		*measurement(row, stage),
		*finish(row, stage),
	]


def of_loading(unit_name, workplace, work_order, codes):
	is_new = frappe.db.get_value("Production Unit", unit_name, "status") == "Free"
	order = active_order.resolve(workplace, work_order, unit_name) if is_new else work_order
	unit, stage = components._planned_unit(unit_name, workplace, order)
	taken = components.prepare(unit, stage.idx, codes)
	joining = _parts(unit, stage)
	return stage, [
		_step(_("Scan a unit"), True),
		*_materials(components.short(unit, stage.idx, taken)),
		*machine(stage, False, any(not step["done"] for step in joining)),
		*joining,
	]


def _entry_stage(order, workplace):
	bom = frappe.db.get_value("Work Order", order, "bom_no")
	route = routes.find_route(bom)
	starts = routes.starts(route, bom) if route else []
	here = [stage for stage in starts if routes._serves(workplace, stage.operation)]
	return (route, here[0]) if len(here) == 1 else (None, None)


def of_new_unit(workplace, chosen):
	order = chosen or (active_order.next_in_queue(workplace) if workplace else None)
	route, stage = _entry_stage(order, workplace) if order else (None, None)
	if not stage:
		return []
	plan = frappe._dict(route=route, work_order=order, components=[])
	return [
		_step(_("Scan a unit")),
		*_materials(requirements.progress(plan, stage.idx)),
		*machine(stage, False, False),
	]
