import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from erpnext.manufacturing.flow import actions, buttons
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


def missing(checklist, ticks):
	return [step for step in checklist.steps if cint(step.required) and step.name not in ticks]


def enforced(route, operation):
	return bool(actions.hooks_of(route, operation, actions.BEFORE_PASS, HOOK_KEY))


def _file(url):
	return {"url": url, "name": url.rsplit("/", 1)[-1]} if url else None


def shown(checklist, ticks, blocking, commands):
	complete = not missing(checklist, ticks)
	return {
		"name": checklist.name,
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
		"enforced": 1 if blocking else 0,
		"blocks_commands": list(commands) if blocking and not complete else [],
	}


def view(unit):
	row = open_row(unit)
	name = row and (row.checklist or find(unit.item_code, row.operation))
	if not name:
		return None
	return {
		**shown(
			frappe.get_cached_doc("Operation Checklist", name),
			_ticks(row),
			enforced(unit.route, row.operation),
			FINISH_COMMANDS,
		),
		"unit": unit.name,
		"operation": row.operation,
		"stage": row.stage_name,
	}


def session_panel(session):
	from erpnext.manufacturing.flow import post_checklist

	unit = session.linked("Production Unit")
	found = view(frappe.get_doc("Production Unit", unit)) if unit else None
	if found and session.state == buttons.STATE:
		found["blocks_commands"] = []
	return {"checklist": found or post_checklist.in_session(session)}


def check_steps(checklist, ticks):
	absent = missing(checklist, ticks)
	if absent:
		frappe.throw(
			_("Tick every checklist step first: {0}").format("; ".join(step.step for step in absent))
		)
	return None


def check_closed(unit, row):
	name = row.checklist or find(unit.item_code, row.operation)
	return check_steps(frappe.get_cached_doc("Operation Checklist", name), _ticks(row)) if name else None


def check(e):
	from erpnext.manufacturing.flow import post_checklist

	return check_closed(e.unit, e.row) if e.unit else post_checklist.check(e.post)


def employee_name(employee):
	return frappe.db.get_value("Employee", employee, "employee_name") if employee else None


def stepped(checklist, ticks, step, done, employee):
	if not checklist or step not in {row.name for row in checklist.steps}:
		frappe.throw(_("The step is not in checklist {0}").format(checklist.name if checklist else ""))
	if not cint(done):
		return {key: value for key, value in ticks.items() if key != step}
	return {**ticks, step: {"by": employee, "by_name": employee_name(employee), "at": str(now_datetime())}}


def tick(unit_name, step, done, employee=None):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = open_row(unit)
	if not row:
		frappe.throw(_("Unit {0} has no stage in progress").format(unit.name))
	name = row.checklist or find(unit.item_code, row.operation)
	if not name:
		frappe.throw(_("Stage {0} has no checklist").format(row.stage_name))
	updated = stepped(frappe.get_cached_doc("Operation Checklist", name), _ticks(row), step, done, employee)
	frappe.db.set_value(
		"Production Unit Stage", row.name, {"checklist": name, "checklist_ticks": json.dumps(updated)}
	)
	return updated


@frappe.whitelist(methods=["POST"])
def tick_step(scanner: str, step: str, done: int = 1):
	from erpnext.devices import scanner_session_api as api
	from erpnext.manufacturing.flow import post_checklist

	row = api._assert_scanner_mine(scanner)
	session = api._read_session(row)
	found = session.get("checklist") or {}
	employee = api._session_employee() or row.employee
	if found.get("unit"):
		tick(found["unit"], step, done, employee)
	elif found.get("post"):
		post_checklist.tick(frappe._dict(found["post"]), step, done, employee)
	else:
		frappe.throw(_("No checklist on this post right now"))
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


def _owner(item_code):
	item = frappe.db.get_value("Item", item_code, ["item_name", "variant_of"], as_dict=True)
	return {
		"item": item_code,
		"item_name": item.item_name,
		"template": item.variant_of,
		"template_name": frappe.db.get_value("Item", item.variant_of, "item_name")
		if item.variant_of
		else None,
	}


def _materials(route, bom):
	from erpnext.manufacturing.flow import requirements

	return [
		{
			**_owner(row.item_code),
			"operation": row.operation,
			"blank": cint(row.blank),
			"batch": cint(row.has_batch_no),
		}
		for row in requirements.layout(route, requirements.bom_items(bom))
		if row.blank or row.has_batch_no
	]


@frappe.whitelist()
def for_route(route: str, bom: str):
	product = _owner(_route_bom(route, bom))
	materials = _materials(route, bom)
	items = {row[key] for row in (product, *materials) for key in ("item", "template") if row[key]}
	return {
		"product": product,
		"materials": materials,
		"checklists": [
			{**_summary(row.name), "operation": row.operation}
			for row in frappe.get_all(
				"Operation Checklist", filters={"item": ("in", list(items))}, fields=["name", "operation"]
			)
		],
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
