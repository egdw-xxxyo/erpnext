"""Pausing a task: every pause is a `Task Pause` row with a required comment.

Pausing a group pauses its whole open subtree with the same reason; those rows remember the
group (`source_task`), so resuming the group resumes exactly them and leaves subtasks that
were paused for their own reason alone.
"""

import frappe
from frappe import _
from frappe.utils import escape_html, now_datetime

from erpnext.projects.board import work
from erpnext.projects.board.dod import CLOSED


def pause(task, reason_type=None, comment=None):
	comment = (comment or "").strip()
	if not comment:
		frappe.throw(_("Say why the task is paused"))
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if doc.status in CLOSED:
		frappe.throw(_("A completed or cancelled task cannot be paused"))
	if _open_rows(task):
		frappe.throw(_("Task is already paused"))

	now = now_datetime()
	user = frappe.session.user
	targets = [task] + [name for name in _open_descendants(doc) if not _open_rows(name)]
	for name in targets:
		_insert_row(name, now, reason_type, comment, user, None if name == task else task)
		frappe.db.set_value("Task", name, "custom_is_paused", 1, update_modified=False)
		work.stop_all(name, "Paused")

	reason = f"{reason_type}: " if reason_type else ""
	text = _("Task paused. {0}{1}").format(reason, comment)
	if len(targets) > 1:
		text += " " + _("Subtasks paused with it: {0}.").format(len(targets) - 1)
	doc.add_comment("Info", text=escape_html(text))
	_post_to_chat(task, text)
	return {"paused": len(targets)}


def resume(task):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	own = _open_rows(task)
	if not own:
		frappe.throw(_("Task is not paused"))
	if any(row.kind == "Status" for row in own):
		# Awaiting Info / Blocked: the hold ends with the status, and the save closes its row.
		doc.status = "In Progress"
		doc.save()
		own = _open_rows(task)
		if not own:
			return {"resumed": 1}
	cascaded = frappe.get_all(
		"Task Pause",
		filters={"parenttype": "Task", "source_task": task, "resumed_on": ["is", "not set"]},
		fields=["name", "parent"],
	)
	now = now_datetime()
	user = frappe.session.user
	for row in own + cascaded:
		frappe.db.set_value(
			"Task Pause", row.name, {"resumed_on": now, "resumed_by": user}, update_modified=False
		)
	for name in {task} | {row.parent for row in cascaded}:
		frappe.db.set_value(
			"Task", name, "custom_is_paused", 1 if _open_rows(name) else 0, update_modified=False
		)

	text = _("Task resumed.")
	if cascaded:
		text += " " + _("Subtasks resumed with it: {0}.").format(len({row.parent for row in cascaded}))
	doc.add_comment("Info", text=escape_html(text))
	_post_to_chat(task, text)
	return {"resumed": 1 + len({row.parent for row in cascaded})}


def _open_rows(task):
	"""Open pauses of the whole task. A person stopping work (kind Person) does not pause the task."""
	rows = frappe.get_all(
		"Task Pause",
		filters={"parenttype": "Task", "parent": task, "resumed_on": ["is", "not set"]},
		fields=["name", "parent", "kind"],
	)
	return [row for row in rows if row.kind != "Person"]


def _open_descendants(doc):
	if doc.lft is None or doc.rgt is None:
		return []
	return frappe.get_all(
		"Task",
		filters={
			"lft": [">", doc.lft],
			"rgt": ["<", doc.rgt],
			"status": ["not in", CLOSED],
		},
		pluck="name",
	)


def _insert_row(task, now, reason_type, comment, user, source_task, kind=None):
	idx = frappe.db.count("Task Pause", {"parenttype": "Task", "parent": task}) + 1
	frappe.get_doc(
		{
			"doctype": "Task Pause",
			"parent": task,
			"parenttype": "Task",
			"parentfield": "custom_pauses",
			"idx": idx,
			"paused_on": now,
			"reason_type": reason_type,
			"comment": comment,
			"paused_by": user,
			"source_task": source_task,
			"kind": kind,
		}
	).db_insert()


def _post_to_chat(task, text):
	from erpnext.crm.page.employee_chat.employee_chat import send_message

	frappe.db.savepoint("task_pause_chat")
	try:
		send_message(message=text, reference_doctype="Task", reference_name=task)
	except Exception:
		frappe.db.rollback(save_point="task_pause_chat")
		frappe.log_error(title=f"Task pause: chat message for {task} failed")
