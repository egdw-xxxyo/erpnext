import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from erpnext.manufacturing.flow import actions
from erpnext.manufacturing.flow.engine import open_row

HOOK_KEY = "check_checklist"
FINISH_COMMANDS = ("CMD-PU-DONE",)


def find(item_code, operation):
	template = frappe.db.get_value("Item", item_code, "variant_of") if item_code else None
	return next(
		(
			name
			for item in (item_code, template)
			if item and operation
			for name in [
				frappe.db.get_value(
					"Operation Checklist", {"item": item, "operation": operation, "enabled": 1}
				)
			]
			if name
		),
		None,
	)


def _ticks(row):
	return (
		json.loads(row.checklist_ticks or "{}")
		if isinstance(row.checklist_ticks, str)
		else (row.checklist_ticks or {})
	)


def _missing(checklist, ticks):
	return [step for step in checklist.steps if cint(step.required) and step.name not in ticks]


def _enforced(unit, row):
	return bool(actions.hooks_of(unit.route, row.operation, actions.BEFORE_PASS, HOOK_KEY))


def _file(url):
	return {"url": url, "name": url.rsplit("/", 1)[-1]} if url else None


def view(unit):
	row = open_row(unit)
	name = row and (row.checklist or find(unit.item_code, row.operation))
	if not name:
		return None
	checklist = frappe.get_cached_doc("Operation Checklist", name)
	ticks = _ticks(row)
	complete = not _missing(checklist, ticks)
	enforced = _enforced(unit, row)
	return {
		"name": checklist.name,
		"unit": unit.name,
		"operation": row.operation,
		"stage": row.stage_name,
		"instruction": checklist.instruction or None,
		"file": _file(checklist.instruction_file),
		"steps": [
			{
				"id": step.name,
				"text": step.step,
				"required": cint(step.required),
				"done": 1 if step.name in ticks else 0,
				"by": (ticks.get(step.name) or {}).get("by_name"),
			}
			for step in checklist.steps
		],
		"complete": 1 if complete else 0,
		"enforced": 1 if enforced else 0,
		"blocks_commands": list(FINISH_COMMANDS) if enforced and not complete else [],
	}


def session_panel(session):
	unit = session.linked("Production Unit")
	return {"checklist": view(frappe.get_doc("Production Unit", unit)) if unit else None}


def check_closed(unit, row):
	name = row.checklist or find(unit.item_code, row.operation)
	missing = _missing(frappe.get_cached_doc("Operation Checklist", name), _ticks(row)) if name else []
	if missing:
		frappe.throw(
			_("Tick every checklist step first: {0}").format("; ".join(step.step for step in missing))
		)
	return None


def _employee_name(employee):
	return frappe.db.get_value("Employee", employee, "employee_name") if employee else None


def tick(unit_name, step, done, employee=None):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = open_row(unit)
	if not row:
		frappe.throw(_("Unit {0} has no stage in progress").format(unit.name))
	name = row.checklist or find(unit.item_code, row.operation)
	if not name:
		frappe.throw(_("Stage {0} has no checklist").format(row.stage_name))
	checklist = frappe.get_cached_doc("Operation Checklist", name)
	if step not in {s.name for s in checklist.steps}:
		frappe.throw(_("The step is not in checklist {0}").format(name))
	ticks = _ticks(row)
	updated = (
		{**ticks, step: {"by": employee, "by_name": _employee_name(employee), "at": str(now_datetime())}}
		if cint(done)
		else {key: value for key, value in ticks.items() if key != step}
	)
	frappe.db.set_value(
		"Production Unit Stage", row.name, {"checklist": name, "checklist_ticks": json.dumps(updated)}
	)
	return updated


@frappe.whitelist(methods=["POST"])
def tick_step(scanner: str, step: str, done: int = 1):
	from erpnext.devices import scanner_session_api as api

	row = api._assert_scanner_mine(scanner)
	session = api._read_session(row)
	unit = (session.get("checklist") or {}).get("unit")
	if not unit:
		frappe.throw(_("No checklist on this post right now"))
	tick(unit, step, done, api._session_employee() or row.employee)
	fresh = api._read_session(api._scanner_row(row.name))
	api._publish_session_update(row.name, fresh)
	return fresh


def _route_bom(route, bom):
	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("read")
	if bom not in {row.bom for row in doc.boms}:
		frappe.throw(_("BOM {0} is not on route {1}").format(bom, route))
	return frappe.db.get_value("BOM", bom, "item")


def _summary(name):
	doc = frappe.get_doc("Operation Checklist", name)
	return {
		"name": doc.name,
		"item": doc.item,
		"enabled": cint(doc.enabled),
		"steps": len(doc.steps),
		"required": sum(cint(step.required) for step in doc.steps),
		"instruction": bool(frappe.utils.strip_html(doc.instruction or "").strip()),
		"file": _file(doc.instruction_file),
	}


def _own(item, operation):
	return frappe.db.get_value("Operation Checklist", {"item": item, "operation": operation})


@frappe.whitelist()
def for_route(route: str, bom: str):
	item = _route_bom(route, bom)
	template = frappe.db.get_value("Item", item, "variant_of")
	operations = {row.operation for row in frappe.get_doc("Process Route", route).stages if row.operation}
	found = {
		operation: next(
			(name for owner in (item, template) if owner for name in [_own(owner, operation)] if name), None
		)
		for operation in operations
	}
	return {
		"item": item,
		"item_name": frappe.db.get_value("Item", item, "item_name"),
		"template": template,
		"template_name": frappe.db.get_value("Item", template, "item_name") if template else None,
		"checklists": {operation: _summary(name) for operation, name in found.items() if name},
	}


@frappe.whitelist()
def load(item: str, operation: str):
	frappe.has_permission("Operation Checklist", "read", throw=True)
	name = _own(item, operation)
	if not name:
		return None
	doc = frappe.get_doc("Operation Checklist", name)
	return {
		"name": doc.name,
		"enabled": cint(doc.enabled),
		"instruction": doc.instruction,
		"instruction_file": doc.instruction_file,
		"steps": [
			{"row_id": step.name, "step": step.step, "required": cint(step.required)} for step in doc.steps
		],
	}


def _rows(steps, known):
	return [
		{
			**({"name": row.get("row_id")} if row.get("row_id") in known else {}),
			"step": (row.get("step") or "").strip(),
			"required": cint(row.get("required")),
		}
		for row in (frappe._dict(value) for value in steps or [])
		if (row.get("step") or "").strip()
	]


@frappe.whitelist(methods=["POST"])
def save(
	item: str,
	operation: str,
	steps: str | list,
	instruction: str | None = None,
	instruction_file: str | None = None,
	enabled: int = 1,
):
	name = _own(item, operation)
	doc = (
		frappe.get_doc("Operation Checklist", name)
		if name
		else frappe.new_doc("Operation Checklist").update({"item": item, "operation": operation})
	)
	doc.check_permission("write" if name else "create")
	rows = _rows(frappe.parse_json(steps), {step.name for step in doc.steps})
	if not rows:
		frappe.throw(_("Add at least one checklist step"))
	doc.update({"instruction": instruction, "instruction_file": instruction_file, "enabled": cint(enabled)})
	doc.set("steps", [])
	[doc.append("steps", row) for row in rows]
	doc.save()
	return _summary(doc.name)
