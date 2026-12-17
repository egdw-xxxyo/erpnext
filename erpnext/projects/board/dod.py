"""Definition of Done on Task.

A DoD row is either a checklist item (`Check`) or a subtask (`Task`). A `Task` row creates a
child Task of this one and is done while that child is Completed. The task completes itself
when every row is done, a completed task with an open row goes back to work, and manual
completion is refused while a row is open.
"""

import frappe
from frappe import _
from frappe.desk.form.assign_to import close_all_assignments
from frappe.utils import add_days, cint, date_diff, getdate, now_datetime, today

CLOSED = ("Completed", "Cancelled")
SUBJECT_LENGTH = 140


def validate_task(doc, method=None):
	_map_legacy_status(doc)
	_sync_deadline(doc)
	_check_after_task(doc)
	_sync_rows(doc)
	_apply_completion(doc)
	_close_pauses_when_finished(doc)
	_stamp_actual_start(doc)


def _map_legacy_status(doc):
	"""Stock Timesheet still sets the pre-v16 status "Working", which this Task no longer has.

	Logging time on a finished task does not reopen it."""
	if doc.status != "Working":
		return
	before = doc.get_doc_before_save()
	doc.status = before.status if before and before.status in CLOSED else "In Progress"


def on_task_update(doc, method=None):
	_shift_followers(doc)
	created = _create_subtasks(doc)
	_propagate_to_holders(doc)
	if created:
		doc.load_from_db()


def on_task_trash(doc, method=None):
	holders = frappe.get_all(
		"Task DoD Item", filters={"task": doc.name, "parenttype": "Task"}, pluck="parent"
	)
	frappe.db.delete("Task DoD Item", {"task": doc.name, "parenttype": "Task"})
	for holder in set(holders) - {doc.name}:
		_recount(holder)


def _sync_rows(doc):
	rows = doc.get("custom_dod") or []
	linked = [row.task for row in rows if row.kind == "Task" and row.task]
	status = (
		dict(
			frappe.get_all("Task", filters={"name": ["in", linked]}, fields=["name", "status"], as_list=True)
		)
		if linked
		else {}
	)
	user = frappe.session.user
	for row in rows:
		if row.kind == "Task":
			row.done = 1 if row.task and status.get(row.task) == "Completed" else 0
		if row.done and not row.done_on:
			row.done_on = now_datetime()
			row.done_by = user
		elif not row.done:
			row.done_on = None
			row.done_by = None

	if any(row.kind == "Task" and not row.task for row in rows) and not doc.is_group:
		_ensure_can_become_group(doc)
		doc.is_group = 1

	doc.custom_dod_total = len(rows)
	doc.custom_dod_done = sum(1 for row in rows if row.done)


def _ensure_can_become_group(doc):
	"""A Group Task's `depends_on` lists its children, so plain dependencies would be re-parented."""
	foreign = [
		row.task
		for row in doc.get("depends_on") or []
		if row.task and frappe.db.get_value("Task", row.task, "parent_task") != doc.name
	]
	if foreign:
		frappe.throw(
			_(
				"Task {0} depends on other tasks ({1}). Remove these dependencies before adding subtasks."
			).format(frappe.bold(doc.subject or doc.name), ", ".join(foreign))
		)


def _apply_completion(doc):
	total = doc.custom_dod_total or 0
	if not total or doc.get("is_template"):
		return
	done = doc.custom_dod_done or 0
	before = doc.get_doc_before_save()
	was_completed = bool(before and before.status == "Completed")

	if doc.status == "Completed" and done < total:
		if not was_completed:
			frappe.throw(
				_("Definition of Done is not met: {0} of {1} items done").format(done, total),
				title=_("Task cannot be completed"),
			)
		doc.status = "In Progress"
		doc.completed_on = None
		doc.completed_by = None
		return

	if done == total and doc.status not in CLOSED and _dependencies_closed(doc):
		doc.status = "Completed"
		doc.completed_on = today()
		doc.completed_by = frappe.session.user
		doc.progress = 100
		if not doc.is_new():
			close_all_assignments(doc.doctype, doc.name, ignore_permissions=True)


def _dependencies_closed(doc):
	tasks = [row.task for row in doc.get("depends_on") or [] if row.task]
	if not tasks:
		return True
	return not frappe.db.exists("Task", {"name": ["in", tasks], "status": ["not in", CLOSED]})


def _close_pauses_when_finished(doc):
	rows = doc.get("custom_pauses") or []
	if doc.status in CLOSED:
		for row in rows:
			if not row.resumed_on:
				row.resumed_on = now_datetime()
				row.resumed_by = frappe.session.user
	doc.custom_is_paused = 1 if any(not row.resumed_on for row in rows) else 0


def _stamp_actual_start(doc):
	"""Work starts when the task leaves New; older tasks keep whatever dates they have."""
	if doc.act_start_date or doc.status == "New" or doc.status in CLOSED:
		return
	before = doc.get_doc_before_save()
	if doc.is_new() or (before and before.status == "New"):
		doc.act_start_date = today()


def _create_subtasks(doc):
	guard = frappe.local.flags.setdefault("dod_creating_rows", set())
	created = False
	for row in doc.get("custom_dod") or []:
		if row.kind != "Task" or row.task or row.name in guard:
			continue
		guard.add(row.name)
		start, end = _child_dates(doc)
		child = frappe.get_doc(
			{
				"doctype": "Task",
				"subject": (row.description or "").strip()[:SUBJECT_LENGTH] or _("Subtask"),
				"description": row.description,
				"project": doc.project,
				"parent_task": doc.name,
				"exp_start_date": start,
				"exp_end_date": end,
				"company": doc.get("company"),
				"custom_is_billable": cint(frappe.db.get_value("Project", doc.project, "custom_is_billable")),
			}
		).insert()
		frappe.db.set_value("Task DoD Item", row.name, "task", child.name, update_modified=False)
		row.task = child.name
		created = True
	return created


def _child_dates(parent):
	end = parent.exp_end_date
	start = parent.exp_start_date
	if start and getdate(start) < getdate() and (not end or getdate(end) >= getdate()):
		start = today()
	if start and end and getdate(start) > getdate(end):
		start = end
	if start and not end:
		end = add_days(start, 0)
	return start, end


def _propagate_to_holders(doc):
	before = doc.get_doc_before_save()
	was_completed = bool(before and before.status == "Completed")
	if was_completed == (doc.status == "Completed"):
		return
	holders = frappe.get_all(
		"Task DoD Item", filters={"task": doc.name, "parenttype": "Task"}, pluck="parent"
	)
	for holder in set(holders) - {doc.name}:
		frappe.get_doc("Task", holder).save(ignore_permissions=True)


def _recount(task):
	rows = frappe.get_all("Task DoD Item", filters={"parent": task, "parenttype": "Task"}, pluck="done")
	frappe.db.set_value(
		"Task",
		task,
		{"custom_dod_total": len(rows), "custom_dod_done": sum(1 for done in rows if done)},
		update_modified=False,
	)


def _sync_deadline(doc):
	"""The deadline is the task's own estimate: the expected end. Subtasks running later do not move it,
	the board shows them as an overrun."""
	doc.custom_deadline = getdate(doc.exp_end_date) if doc.exp_end_date else None


def _check_after_task(doc):
	after = doc.get("custom_after_task")
	if not after:
		return
	if after == doc.name:
		frappe.throw(_("A task cannot start after itself"))
	prev = frappe.db.get_value(
		"Task", after, ["subject", "status", "exp_end_date", "completed_on"], as_dict=True
	)
	if not prev:
		return
	before = doc.get_doc_before_save()
	starting = doc.status not in ("New", "Cancelled") and (not before or before.status == "New")
	if starting and prev.status != "Completed":
		frappe.throw(
			_("Task {0} can start only after {1} is completed").format(
				frappe.bold(doc.subject), frappe.bold(prev.subject)
			),
			title=_("Previous task is not finished"),
		)
	earliest = _earliest_start(prev)
	if doc.status == "New" and earliest and doc.exp_start_date and getdate(doc.exp_start_date) < earliest:
		length = date_diff(doc.exp_end_date, doc.exp_start_date) if doc.exp_end_date else 0
		doc.exp_start_date = earliest
		doc.exp_end_date = add_days(earliest, max(length, 0))


def _earliest_start(prev):
	"""A task waiting for `prev` starts the day it was completed, or the day after its planned end."""
	if prev.status == "Completed":
		return getdate(prev.completed_on) if prev.completed_on else None
	if prev.status == "Cancelled" or not prev.exp_end_date:
		return None
	return add_days(getdate(prev.exp_end_date), 1)


def _shift_followers(doc):
	before = doc.get_doc_before_save()
	if not before or not doc.exp_end_date:
		return
	if before.exp_end_date and getdate(before.exp_end_date) == getdate(doc.exp_end_date):
		return
	for name in frappe.get_all(
		"Task", filters={"custom_after_task": doc.name, "status": "New"}, pluck="name"
	):
		frappe.get_doc("Task", name).save(ignore_permissions=True)
