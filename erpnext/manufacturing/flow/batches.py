import frappe
from frappe import _
from frappe.utils import cint, nowdate

from erpnext.manufacturing.flow import actions, batch_qc, measure, post_checklist, requirements, routes

TEMPLATE = "batch_template"
OPENED = "batch_no"
FINISH = "batch_finish"


def _route_items(route):
	return {
		code
		for bom in routes.route_boms(route, is_active=1)
		for code, _op, _qty, _flags in requirements.bom_items(bom)
	}


def _batch_stages(route):
	doc = routes.route_doc(route)
	tracked = {row.branch_name for row in doc.branches if row.tracks == actions.BATCH}
	return [row for row in doc.stages if row.branch in tracked and row.inspection_template]


def _candidates(item_code, workplace):
	return [
		frappe._dict(route=route, stage=row)
		for route in frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
		for row in _batch_stages(route)
		if routes._serves(workplace, row.operation) and item_code in _route_items(route)
	]


def inspection_stage(item_code, workplace):
	found = _candidates(item_code, workplace)
	if not found:
		frappe.throw(
			_(
				"Workplace {0} inspects {1} on no active route: set the measurement on a batch stage of the route"
			).format(workplace, item_code)
		)
	templates = sorted({row.stage.inspection_template for row in found})
	if len(templates) > 1:
		frappe.throw(
			_("Routes measure {0} differently on workplace {1}: {2}").format(
				item_code, workplace, ", ".join(templates)
			)
		)
	return found[0]


def opened(batch, workplace, command):
	found = inspection_stage(batch.item, workplace)
	return {TEMPLATE: found.stage.inspection_template, OPENED: batch.name, FINISH: command}


def _checklist(found, workplace, item_code, batch_no, commands=()):
	return post_checklist.of_stage(found.route, found.stage, workplace, item_code, batch_no, commands)


def checklist_post(session):
	batch_no = session.context.get(OPENED)
	item_code = batch_no and frappe.db.get_value("Batch", batch_no, "item")
	found = _candidates(item_code, session.workplace) if item_code and session.workplace else []
	return (
		_checklist(found[0], session.workplace, item_code, batch_no, [session.context.get(FINISH)])
		if found
		else None
	)


def _inspection(batch, stage, values, inspection_type):
	qi = frappe.new_doc("Quality Inspection")
	qi.update(
		{
			"inspection_type": inspection_type,
			"report_date": nowdate(),
			"sample_size": 1,
			"item_code": batch.item,
			"batch_no": batch.name,
			"quality_inspection_template": stage.inspection_template,
			"inspected_by": frappe.session.user,
			"measurement_source": "Manual",
			"remarks": _("Batch {0}, stage {1}").format(batch.name, stage.stage_name),
		}
	)
	qi.get_item_specification_details()
	absent = [row.specification for row in qi.readings if measure._blank(values.get(row.specification))]
	if absent:
		frappe.throw(_("Enter the readings: {0}").format(", ".join(absent)))
	[measure._fill(row, values[row.specification]) for row in qi.readings]
	qi.flags.ignore_permissions = True
	qi.flags.ignore_mandatory = True
	qi.insert()
	qi.submit()
	return qi


def record(batch_no, workplace, values, inspection_type="Incoming", employee=None):
	batch_qc.check_inspectable(batch_no)
	batch = frappe.get_doc("Batch", batch_no)
	found = inspection_stage(batch.item, workplace)
	post = _checklist(found, workplace, batch.item, batch.name)
	before = post_checklist.before(post, found.stage)
	qi = _inspection(batch, found.stage, values or {}, inspection_type)
	passed = qi.status == "Accepted"
	batch_qc.set_result(batch_no, passed)
	notes = actions.run_for(found.route, actions.MEASURED, found.stage, batch=batch, inspection=qi)
	post_checklist.close(post, qi.doctype, qi.name, employee)
	return frappe._dict(inspection=qi, passed=passed, notes=[*before, *notes])


def reading_text(qi):
	return ", ".join(
		f"{row.specification}: {row.reading_1 if cint(row.numeric) else row.reading_value}"
		for row in qi.readings
	)


def session_fields(script, frame):
	template = (frame.get("context") or {}).get(TEMPLATE)
	return [
		measure.reading_field(reading, frame.get("state"))
		for reading in measure.template_readings(template)
		if template
	]
