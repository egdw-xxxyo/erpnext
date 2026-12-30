import frappe
from frappe import _
from frappe.utils import flt, get_datetime

from erpnext.devices import spool_qc
from erpnext.manufacturing.flow import actions, breaks, buttons, engine, routes


def _unit_for(identifier):
	code = (identifier or "").strip()
	if code and frappe.db.exists("Production Unit", code):
		return code
	return code and frappe.db.get_value("Serial No", code, "production_unit")


def unit_on(workplace):
	open_here = frappe.get_all(
		"Production Unit Stage",
		filters={"workplace": workplace, "parenttype": "Production Unit", "finished_on": ("is", "not set")},
		pluck="parent",
		distinct=True,
	)
	return open_here[0] if len(open_here) == 1 else None


def _skipped(reason, **extra):
	return {"status": "skipped", "reason": reason, **extra}


def _ensure_open(unit_name, workplace, employee):
	row = engine.open_on_workplace(unit_name, workplace)
	return row or engine.open_row(engine.start_stage(unit_name, workplace, employee))


def _record(unit_name, row_name, inspection):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = next(r for r in unit.stages if r.name == row_name)
	row.quality_inspection = inspection.name
	actions.run(
		actions.MEASURED, unit, routes.stage(unit.route, row.stage_no), row=row, inspection=inspection
	)
	unit.save(ignore_permissions=True)


def _source_batch(unit):
	return next((row.batch_no for row in unit.components if row.batch_no), None)


@engine.atomic
def _measure(unit_name, workplace, employee, payload, cfg, log):
	row = _ensure_open(unit_name, workplace.name, employee)
	unit = frappe.get_doc("Production Unit", unit_name)
	stage = routes.stage(unit.route, row.stage_no)
	if not stage.inspection_template:
		frappe.throw(_("Stage {0} has no measurement").format(stage.stage_name))
	qi = spool_qc.build_quality_inspection(
		unit.item_code,
		payload,
		cfg,
		log,
		batch_no=_source_batch(unit),
		template=stage.inspection_template,
	)
	if not qi:
		return None
	qi.flags.ignore_permissions = True
	qi.insert()
	qi.submit()
	_record(unit_name, row.name, qi)
	if qi.status == "Accepted" and stage.auto_pass:
		engine.finish_stage(unit_name, "Passed", quality_inspection=qi.name, employee=employee)
	return qi


def handle_measurement(e):
	log = spool_qc._event_logger(e)
	payload = e.get("payload")
	if not isinstance(payload, dict):
		return _skipped("bad_payload")
	identifier = e.get("serial_no")
	unit_name = _unit_for(identifier)
	if not unit_name:
		log("Measurement is not for a production unit", level="WARN", identifier=identifier)
		return _skipped("unknown_unit", identifier=identifier)
	workplace = e.get("workplace")
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	if (
		row
		and row.workplace != workplace.name
		and buttons.measured_on(unit, routes.stage(unit.route, row.stage_no))
	):
		log("Length measured while the unit is on another stage", unit=unit_name, stage=row.stage_name)
		return _skipped("length_only", unit=unit_name)
	cfg = spool_qc._get_config(workplace.get("otdr_configuration"))
	employee = e.get("employee") or frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
	qi = _measure(unit_name, workplace, employee, payload, cfg, log)
	if not qi:
		return _skipped("no_inspection", unit=unit_name)
	passed = qi.status == "Accepted"
	log("Production unit measured", unit=unit_name, quality_inspection=qi.name, status=qi.status)
	return {
		"status": "ok",
		"serial_no": frappe.db.get_value("Production Unit", unit_name, "serial_no"),
		"production_unit": unit_name,
		"item_code": qi.item_code,
		"quality_inspection": qi.name,
		"qi_status": qi.status,
		"verdict": "Pass" if passed else "Fail",
	}


def measurement_handler(e):
	if e.get("scan_type") != "otdr_measurement" or not e.get("workplace"):
		return None
	return handle_measurement(e)


def _wound_since(unit, fiber):
	stages = {c.stage_no for c in fiber}
	moments = [
		*(c.added_on for c in fiber if c.added_on),
		*(row.started_on for row in unit.stages if row.stage_no in stages and row.result != "Cancelled"),
	]
	return max((get_datetime(value) for value in moments), default=None)


def fiber_length(unit):
	since = _wound_since(unit, breaks.material(unit))
	if not since:
		return None
	found = frappe.get_all(
		"OTDR Measurement",
		filters={"production_unit": unit.name, "distance_km": (">", 0), "measured_on": (">=", since)},
		pluck="distance_km",
		order_by="measured_on desc",
		limit=1,
	)
	return flt(found[0]) if found else None
