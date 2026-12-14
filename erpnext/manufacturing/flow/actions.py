from functools import lru_cache, reduce

import frappe
from frappe import _

from erpnext.manufacturing.flow import hook_params

COMPONENT = "Component"
START = "Start"
BEFORE_PASS = "Before Pass"
AFTER_PASS = "After Pass"
MEASURED = "Measured"
REPAIR = "Repair"
BREAK = "Break"
EVENTS = (COMPONENT, START, BEFORE_PASS, AFTER_PASS, MEASURED, REPAIR, BREAK)

ENTER_STOCK = "enter_stock"
UNIT = "Unit"


@lru_cache(maxsize=256)
def _compiled(name, modified, script):
	namespace = {"__name__": f"flow_hook_{name}"}
	code = compile(script, f"<Flow Hook {name}>", "exec")
	exec(code, namespace)  # nosemgrep: frappe-semgrep-rules.rules.security.frappe-codeinjection-eval
	return namespace


def _children(doctype, fields):
	return reduce(
		lambda found, row: {**found, row.parent: (*found.get(row.parent, ()), row)},
		frappe.get_all(
			doctype,
			filters={"parenttype": "Flow Hook"},
			fields=["parent", *fields],
			order_by="idx asc",
		),
		{},
	)


def _events():
	return {
		parent: tuple(row.event for row in rows)
		for parent, rows in _children("Flow Hook Event", ["event"]).items()
	}


def _params():
	return {
		parent: hook_params.declared(rows)
		for parent, rows in _children(
			"Flow Hook Param",
			["fieldname", "label", "fieldtype", "options", "reqd", "link_filters", "description"],
		).items()
	}


def _definition(row, events, params):
	namespace = _compiled(row.name, str(row.modified), row.script)
	return {
		"label": row.label,
		"description": row.description,
		"events": events.get(row.name, ()),
		"params": params.get(row.name, []),
		"tracks": (row.tracks or UNIT,),
		"run": namespace["run"],
		"measured": namespace.get("measured"),
	}


def registry():
	events = _events()
	params = _params()
	return {
		row.name: _definition(row, events, params)
		for row in frappe.get_all(
			"Flow Hook",
			filters={"enabled": 1},
			fields=["name", "label", "description", "tracks", "script", "modified"],
		)
	}


def hooks_of(route, operation=None, event=None, action=None):
	return [
		row
		for row in frappe.get_cached_doc("Process Route", route).stage_hooks
		if (not operation or row.operation == operation)
		and (not event or row.event == event)
		and (not action or row.action == action)
	]


def _block(name):
	block = registry().get(name)
	if not block:
		frappe.throw(_("Hook {0} is not registered").format(name))
	return block


def _traced(hook, event, stage, call):
	trace = frappe.flags.flow_trace
	if not isinstance(trace, list):
		return call()
	entry = {
		"hook": hook.action,
		"event": event,
		"stage": stage.stage_name,
		"params": hook_params.values(hook),
	}
	try:
		result = call()
	except Exception as error:
		trace.append({**entry, "error": str(error) or type(error).__name__})
		raise
	trace.append({**entry, "result": result})
	return result


def run_for(route, event, stage, **context):
	return [
		result
		for hook in hooks_of(route, stage.operation, event)
		for result in [
			_traced(
				hook,
				event,
				stage,
				lambda hook=hook: _block(hook.action)["run"](
					frappe._dict(
						stage=stage, hook=hook, params=hook_params.values(hook), event=event, **context
					)
				),
			)
		]
		if result
	]


def run(event, unit, stage, **context):
	return run_for(unit.route, event, stage, unit=unit, **context)


def tracks_of(block):
	return block.get("tracks", (UNIT,))


def suggested_length(unit, stage):
	return next(
		(
			length
			for hook in hooks_of(unit.route, stage.operation, BREAK)
			for measured in [_block(hook.action).get("measured")]
			for length in [measured and measured(unit)]
			if length is not None
		),
		None,
	)


@frappe.whitelist()
def available():
	frappe.has_permission("Process Route", "read", throw=True)
	return {
		name: {
			"label": _(block["label"]),
			"description": block["description"],
			"events": block["events"],
			"params": [
				{**param, "label": _(param["label"]), "description": _(param["description"] or "")}
				for param in block.get("params", [])
			],
			"tracks": tracks_of(block),
		}
		for name, block in registry().items()
	}


@frappe.whitelist()
def routes_using(hook: str):
	frappe.has_permission("Flow Hook", "read", hook, throw=True)
	return frappe.get_all(
		"Process Route Hook",
		filters={"action": hook, "parenttype": "Process Route"},
		pluck="parent",
		distinct=True,
		order_by="parent asc",
	)
