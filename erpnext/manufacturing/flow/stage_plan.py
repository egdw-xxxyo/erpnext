import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import (
	actions,
	blank_post,
	checklist,
	counted,
	requirements,
	routes,
	stage_steps,
)


def _materials(route, bom, stage):
	return [
		stage_steps.scan_text(
			{**row, "required": flt(row.qty, 6)}, f"{flt(row.qty, 6):g}{stage_steps.uom_text(row.uom)}"
		)
		for row in requirements.layout(route, requirements.bom_items(bom))
		if row.stage_no == stage.idx and row.scan
	]


def _ready_parts(route, bom, stage):
	return [
		_("Take ready parts: {0} × {1}").format(row.branch_name, counted.per(route, row, bom))
		for row in routes.counted_joining(route, stage.operation, bom)
	]


def _checklist(route, stage, item_codes):
	found = next(
		(name for item in item_codes for name in [checklist.find(item, stage.operation)] if name), None
	)
	if not found:
		return []
	steps = frappe.get_cached_doc("Operation Checklist", found).steps
	needed = sum(cint(step.required) for step in steps)
	if needed and checklist.enforced(route, stage.operation):
		return [_("Tick the required checklist steps: {0}").format(needed)]
	return [_("Look at the checklist: {0} steps, it does not block").format(len(steps))]


def _texts(steps):
	return [step["text"] for step in steps]


def _unit(route, bom, stage, branch):
	joining = routes.joining(route, stage.operation, bom)
	row = frappe._dict(inspection_required=bool(stage.inspection))
	return [
		_("Scan a unit"),
		*_materials(route, bom, stage),
		*_texts(stage_steps.machine(stage, False, bool(joining))),
		*(_("Scan the finished part: {0}").format(found.branch_name) for found in joining),
		*_ready_parts(route, bom, stage),
		*_checklist(route, stage, [frappe.db.get_value("BOM", bom, "item")]),
		*_texts(stage_steps.measurement(row, stage)),
		*_texts(stage_steps.finish(row, stage)),
	]


def _quantity(route, bom, stage, branch):
	before = [row for row in routes.path(route, stage.branch, bom) if row.idx < stage.idx]
	return [
		*([_("Take the parts from stage «{0}»").format(before[-1].stage_name)] if before else []),
		*_ready_parts(route, bom, stage),
		*_checklist(route, stage, [frappe.db.get_value("BOM", bom, "item")]),
		_("Enter how many are done and press «{0}»").format(counted.COMMANDS[counted.RECORD][0]),
	]


def _blank(route, bom, stage, branch):
	items = requirements._blanks_of(route, branch, bom)
	return [
		_("Take a blank: {0}").format(", ".join(_name(item) for item in items) or "—"),
		*_checklist(route, stage, items),
		_("Press «{0}» or «{1}»").format(
			*(blank_post.COMMANDS[key][0] for key in (blank_post.OK, blank_post.BAD))
		),
	]


def _batch(route, bom, stage, branch):
	if not stage.inspection_template:
		return []
	items = [
		row.item_code
		for row in requirements.layout(route, requirements.bom_items(bom))
		if row.has_batch_no and row.operation == branch.merge_operation
	]
	return [
		_("Scan the batch: {0}").format(", ".join(_name(item) for item in items) or "—"),
		*_checklist(route, stage, items),
		_("Enter the readings and finish"),
	]


def _name(item_code):
	return f"{frappe.get_cached_value('Item', item_code, 'item_name')} ({item_code})"


PLANS = {actions.UNIT: _unit, actions.QUANTITY: _quantity, actions.BLANK: _blank, actions.BATCH: _batch}
EMPTY = {
	actions.BATCH: "The post does nothing at this stage yet: a batch is opened only for a measurement",
}


def _of_stage(route, bom, stage, branch, operations):
	tracks = branch.tracks if branch else actions.UNIT
	if operations and stage.operation not in operations and tracks in (actions.UNIT, actions.QUANTITY):
		return {"steps": [], "note": _("This BOM has no such operation: the stage is skipped")}
	steps = PLANS[tracks](route, bom, stage, branch)
	return {"steps": steps, "note": None if steps else _(EMPTY[tracks])}


@frappe.whitelist()
def for_route(route: str, bom: str):
	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("read")
	if bom not in {row.bom for row in doc.boms}:
		frappe.throw(_("BOM {0} is not on route {1}").format(bom, route))
	branches = {row.branch_name: row for row in doc.branches}
	operations = routes.bom_operations(bom)
	return {
		stage.operation: _of_stage(doc.name, bom, stage, branches.get(stage.branch), operations)
		for stage in doc.stages
	}
