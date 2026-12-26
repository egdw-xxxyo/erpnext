import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

from erpnext.manufacturing.flow import actions, engine, routes

SOURCES = ("Manual", "Scanner", "Device", "App")


def template_readings(template):
	if not template:
		return []
	return [
		{
			"specification": row.specification,
			"numeric": cint(row.numeric),
			"min_value": row.min_value,
			"max_value": row.max_value,
			"value": row.value,
			"formula_based_criteria": cint(row.formula_based_criteria),
		}
		for row in frappe.get_all(
			"Item Quality Inspection Parameter",
			filters={"parent": template, "parenttype": "Quality Inspection Template"},
			fields=[
				"specification",
				"numeric",
				"min_value",
				"max_value",
				"value",
				"formula_based_criteria",
				"idx",
			],
			order_by="idx asc",
		)
	]


def _blank(value):
	return value is None or str(value).strip() == ""


def _fill(reading, value):
	if cint(reading.numeric):
		reading.reading_1 = str(flt(value))
	else:
		reading.reading_value = str(value)
	reading.manual_inspection = 0


def _inspection(unit, stage, values, source):
	qi = frappe.new_doc("Quality Inspection")
	qi.update(
		{
			"inspection_type": "In Process",
			"report_date": nowdate(),
			"sample_size": 1,
			"item_code": unit.item_code,
			"item_serial_no": unit.serial_no,
			"quality_inspection_template": stage.inspection_template,
			"inspected_by": frappe.session.user,
			"production_unit": unit.name,
			"route_stage": stage.idx,
			"measurement_source": source,
			"remarks": _("Unit {0}, stage {1}").format(unit.name, stage.stage_name),
		}
	)
	qi.get_item_specification_details()
	absent = [row.specification for row in qi.readings if _blank(values.get(row.specification))]
	if absent:
		frappe.throw(_("Enter the readings: {0}").format(", ".join(absent)))
	[_fill(row, values[row.specification]) for row in qi.readings]
	qi.flags.ignore_permissions = True
	qi.flags.ignore_mandatory = True
	qi.insert()
	qi.submit()
	return qi


def _attach(files, qi_name):
	[
		frappe.db.set_value(
			"File",
			name,
			{"attached_to_doctype": "Quality Inspection", "attached_to_name": qi_name},
		)
		for url in files or ()
		for name in frappe.get_all(
			"File",
			filters={"file_url": url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")},
			pluck="name",
		)
	]


def _ensure_open(unit_name, workplace, employee):
	row = engine.open_on_workplace(unit_name, workplace) if workplace else None
	if row:
		return row
	if workplace and employee:
		return engine.open_row(engine.start_stage(unit_name, workplace, employee))
	row = engine.open_row(frappe.get_doc("Production Unit", unit_name))
	if not row:
		frappe.throw(_("Unit {0} has no stage in progress").format(unit_name))
	return row


@engine.atomic
def record_result(
	unit_name, values, source="Manual", workplace=None, employee=None, files=None, auto_pass=False
):
	if source not in SOURCES:
		frappe.throw(_("Unknown measurement source {0}").format(source))
	row_name = _ensure_open(unit_name, workplace, employee).name
	unit = frappe.get_doc("Production Unit", unit_name)
	row = next(r for r in unit.stages if r.name == row_name)
	stage = routes.stage(unit.route, row.stage_no)
	if not stage.inspection_template:
		frappe.throw(_("Stage {0} has no measurement").format(stage.stage_name))
	qi = _inspection(unit, stage, values or {}, source)
	_attach(files, qi.name)
	row.update({"quality_inspection": qi.name, "measurement_source": source})
	engine._note_all(unit, actions.run(actions.MEASURED, unit, stage, row=row, inspection=qi))
	unit.save(ignore_permissions=True)
	if auto_pass and qi.status == "Accepted":
		engine.finish_stage(unit_name, "Passed", quality_inspection=qi.name, employee=employee)
	return {
		"unit": unit_name,
		"stage_no": row.stage_no,
		"quality_inspection": qi.name,
		"status": qi.status,
		"readings": [
			{
				"specification": r.specification,
				"value": r.reading_1 if cint(r.numeric) else r.reading_value,
				"status": r.status,
			}
			for r in qi.readings
		],
	}


def adapters():
	return {
		name: path
		for entry in frappe.get_hooks("measurement_adapters")
		for name, path in [entry.split(":", 1)]
	}


def values_adapter(payload, unit, stage):
	return dict(payload or {})


def record_device_result(unit_name, adapter, payload, workplace=None, employee=None):
	path = adapters().get(adapter)
	if not path:
		frappe.throw(_("Measurement adapter {0} is not registered").format(adapter))
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	stage = routes.stage(unit.route, row.stage_no if row else unit.next_stage)
	values = frappe.get_attr(path)(payload, unit, stage)
	return record_result(
		unit_name, values, source="Device", workplace=workplace, employee=employee, auto_pass=stage.auto_pass
	)


READING = "reading:"


def reading_field(reading, state="in_stage"):
	numeric = cint(reading["numeric"])
	limits = [
		f"{flt(v):g}" for v in (reading["min_value"], reading["max_value"]) if numeric and v is not None
	]
	return {
		"key": READING + reading["specification"],
		"label": reading["specification"],
		"fieldtype": "Float" if numeric else "Select" if reading["value"] else "Data",
		"options": None
		if numeric or not reading["value"]
		else "\n".join([reading["value"], _("Does not match")]),
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": state,
		"description": _("Allowed {0}").format("–".join(limits)) if limits else None,
	}


def session_fields(script, frame):
	context = frame.get("context") or {}
	unit_name = context.get("unit")
	if frame.get("state") != "in_stage" or not unit_name:
		return []
	if not frappe.db.exists("Production Unit", unit_name):
		return []
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	stage = row and routes.stage(unit.route, row.stage_no)
	return (
		[reading_field(r) for r in template_readings(stage.inspection_template)]
		if stage and row.inspection_required
		else []
	)


def readings_of(context):
	return {
		key.removeprefix(READING): value
		for key, value in (context or {}).items()
		if key.startswith(READING) and not _blank(value)
	}


def without_readings(context):
	return {key: value for key, value in (context or {}).items() if not key.startswith(READING)}
