import json

import frappe
from frappe.utils import add_days, cint, now_datetime

from erpnext.manufacturing.flow import actions, checklist

RECORD = "Checklist Record"


def of_stage(route, stage, workplace, item_code, subject, commands):
	return frappe._dict(
		route=route,
		operation=stage.operation,
		stage_name=stage.stage_name,
		workplace=workplace,
		item_code=item_code,
		subject=subject,
		commands=list(commands),
	)


def _open(post, name):
	return frappe.db.get_value(
		RECORD,
		{
			"checklist": name,
			"operation": post.operation,
			"workplace": post.workplace,
			"subject": post.subject,
			"closed": 0,
			"creation": (">", add_days(now_datetime(), -1)),
		},
		["name", "ticks"],
		as_dict=True,
		order_by="creation desc",
	)


def _state(post):
	name = checklist.find(post.item_code, post.operation)
	if not name:
		return None, {}, None
	record = _open(post, name)
	return (
		frappe.get_cached_doc("Operation Checklist", name),
		json.loads(record.ticks or "{}") if record else {},
		record and record.name,
	)


def view(post):
	found, ticks, _record = _state(post)
	if not found:
		return None
	enforced = checklist.enforced(post.route, post.operation)
	return {
		**checklist.shown(found, ticks, enforced, post.commands),
		"post": dict(post),
		"operation": post.operation,
		"stage": post.stage_name,
	}


def _posts(session):
	from erpnext.manufacturing.flow import batches, blank_post, counted

	return [
		post
		for of_session in (counted.checklist_post, blank_post.checklist_post, batches.checklist_post)
		for post in [of_session(session)]
		if post
	]


def in_session(session):
	views = [found for post in _posts(session) for found in [view(post)] if found]
	return next((found for found in views if found["blocks_commands"]), views[0] if views else None)


def tick(post, step, done, employee=None):
	found, ticks, record = _state(post)
	updated = checklist.stepped(found, ticks, step, done, employee)
	if record:
		frappe.db.set_value(RECORD, record, "ticks", json.dumps(updated))
		return updated
	frappe.get_doc(
		{
			"doctype": RECORD,
			"checklist": found.name,
			"route": post.route,
			"operation": post.operation,
			"stage_name": post.stage_name,
			"workplace": post.workplace,
			"item_code": post.item_code,
			"subject": post.subject,
			"ticks": json.dumps(updated),
		}
	).insert(ignore_permissions=True)
	return updated


def check(post):
	found, ticks, _record = _state(post)
	return checklist.check_steps(found, ticks) if found else None


def before(post, stage):
	return actions.run_for(post.route, actions.BEFORE_PASS, stage, post=post)


def _summary(found, ticks):
	return "\n".join(
		f"{'✓' if step.name in ticks else '–'} {step.step}"
		+ (f" ({ticks[step.name]['by_name']})" if (ticks.get(step.name) or {}).get("by_name") else "")
		for step in found.steps
	)


def close(post, doctype, name, employee=None):
	found, ticks, record = _state(post)
	if not record:
		return
	frappe.db.set_value(
		RECORD,
		record,
		{
			"closed": 1,
			"employee": employee,
			"employee_name": checklist.employee_name(employee),
			"reference_doctype": doctype,
			"reference_name": name,
			"summary": _summary(found, ticks),
			"complete": cint(not checklist.missing(found, ticks)),
		},
	)
