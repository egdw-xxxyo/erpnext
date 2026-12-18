"""Who worked on a task and for how long: Start / Pause / Stop work buttons.

Every stretch of work is a `Task Work Log` record (user, start, end, hours). Records are written
only here and nobody can edit them. Start assigns the task to the user and moves it to In Progress;
a user may work on several tasks at once. Time runs only while the task is In Progress: the moment
its status changes to anything else, or it is paused, every open session is closed and logged.
"""

import frappe
from frappe import _
from frappe.desk.form import assign_to
from frappe.utils import flt, get_datetime, now_datetime, time_diff_in_seconds

from erpnext.projects.board import paid_time
from erpnext.projects.board.dod import CLOSED

DOCTYPE = "Task Work Log"
IN_PROGRESS = "In Progress"
STARTABLE = ("New", IN_PROGRESS)


@frappe.whitelist()
def start(task: str):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("read")
	if doc.status in CLOSED:
		frappe.throw(_("A completed or cancelled task cannot be worked on"))
	if doc.status not in STARTABLE:
		frappe.throw(
			_("Work can only be done on a task that is In Progress. Change the status of the task first")
		)
	if doc.get("custom_is_paused"):
		frappe.throw(_("The task is paused. Resume it first"))
	user = frappe.session.user
	if _open(task, user):
		frappe.throw(_("You are already working on this task"))

	now = now_datetime()
	if user not in (frappe.parse_json(doc.get("_assign") or "[]") or []):
		assign_to._add({"assign_to": [user], "doctype": "Task", "name": task}, ignore_permissions=True)
	if doc.status != IN_PROGRESS:
		frappe.db.set_value("Task", task, "status", IN_PROGRESS)
		doc.add_comment("Info", _("Status changed to {0}: work started").format(_(IN_PROGRESS)))

	_end_person_pauses(task, user, now)
	frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"task": task,
			"project": doc.project,
			"user": user,
			"started_on": now,
		}
	).insert(ignore_permissions=True)
	_publish(doc.project)
	return summary(task)


@frappe.whitelist()
def pause(task: str, reason_type: str | None = None, comment: str | None = None, move_to: str | None = None):
	return _end(task, "Paused", reason_type, comment, move_to)


@frappe.whitelist()
def stop(task: str, reason_type: str | None = None, comment: str | None = None, move_to: str | None = None):
	return _end(task, "Stopped", reason_type, comment, move_to)


@frappe.whitelist()
def get(task: str):
	frappe.has_permission("Task", "read", task, throw=True)
	return summary(task)


def summary(task):
	"""Per person: total hours, number of stretches, last activity and whether they work now."""
	now = now_datetime()
	rows = frappe.get_all(
		DOCTYPE,
		filters={"task": task},
		fields=["user", "started_on", "ended_on", "hours"],
		order_by="started_on asc",
	)
	people = {}
	for row in rows:
		p = people.setdefault(
			row.user,
			{"user": row.user, "hours": 0, "sessions": 0, "last": None, "working_since": None},
		)
		p["sessions"] += 1
		if row.ended_on:
			p["hours"] += flt(row.hours)
			p["last"] = max(filter(None, [p["last"], get_datetime(row.ended_on)]))
		else:
			p["hours"] += time_diff_in_seconds(now, row.started_on) / 3600
			p["working_since"] = row.started_on
			p["last"] = now
	users = list(people)
	info = (
		{
			u.name: u
			for u in frappe.get_all(
				"User", filters={"name": ["in", users]}, fields=["name", "full_name", "user_image"]
			)
		}
		if users
		else {}
	)
	# Hours are paid hours: the timer never counts for more than the Attendance Sheet allows that day.
	for user, p in people.items():
		p["logged_hours"] = flt(p["hours"], 4)
		p["hours"] = paid_time.user_hours(user, now).get(task, 0.0)
	result = []
	for p in sorted(people.values(), key=lambda p: -p["hours"]):
		u = info.get(p["user"]) or {}
		p["full_name"] = u.get("full_name") or p["user"]
		p["user_image"] = u.get("user_image")
		p["hours"] = flt(p["hours"], 4)
		result.append(p)
	mine = people.get(frappe.session.user)
	return {
		"task": task,
		"now": now,
		"people": result,
		"total_hours": flt(sum(p["hours"] for p in result), 4),
		"working_since": mine and mine["working_since"],
	}


def working_now(tasks):
	"""{task: [users working on it right now]} for the board."""
	if not tasks:
		return {}
	result = {}
	for row in frappe.get_all(
		DOCTYPE,
		filters={"task": ["in", tasks], "ended_on": ["is", "not set"]},
		fields=["task", "user"],
	):
		result.setdefault(row.task, []).append(row.user)
	return result


def stop_unless_in_progress(doc, method=None):
	"""Only an In Progress task takes time: any other status closes the open sessions."""
	if doc.status != IN_PROGRESS:
		stop_all(doc.name, "Stopped")


def stop_all(task, how="Stopped"):
	now = now_datetime()
	for row in frappe.get_all(DOCTYPE, filters={"task": task, "ended_on": ["is", "not set"]}, pluck="name"):
		_close(row, now, how)


def _end(task, how, reason_type=None, comment=None, move_to=None):
	"""Close the user's sessions and record why in the task's pauses (kind Person)."""
	frappe.has_permission("Task", "read", task, throw=True)
	comment = (comment or "").strip()
	if not comment:
		frappe.throw(_("Say why you stop working on the task"))
	user = frappe.session.user
	rows = _open(task, user)
	if not rows:
		frappe.throw(_("You are not working on this task"))
	now = now_datetime()
	for row in rows:
		_close(row, now, how)
	from erpnext.projects.board import pauses
	from erpnext.projects.board.holds import HOLD

	_end_person_pauses(task, user, now)
	if move_to:
		# The last one to stop may hold the whole task: its hold row carries the reason.
		if move_to not in HOLD:
			frappe.throw(_("The task can only be moved to Blocked or Awaiting Info"))
		if frappe.db.exists(DOCTYPE, {"task": task, "ended_on": ["is", "not set"]}):
			frappe.throw(_("Other people are still working on the task"))
		doc = frappe.get_doc("Task", task)
		doc.check_permission("write")
		doc.status = move_to
		doc.custom_hold_reason = reason_type
		doc.custom_hold_comment = comment
		doc.save()
	else:
		pauses._insert_row(task, now, reason_type, comment, user, None, kind="Person")
	reason = f"{reason_type}: " if reason_type else ""
	frappe.get_doc("Task", task).add_comment(
		"Info",
		text=frappe.utils.escape_html(
			_("{0} stopped work on the task. {1}{2}").format(frappe.utils.get_fullname(user), reason, comment)
		),
	)
	_publish(frappe.db.get_value("Task", task, "project"))
	return summary(task)


def _end_person_pauses(task, user, now):
	"""Starting work again ends the person's own open pause."""
	for name in frappe.get_all(
		"Task Pause",
		filters={
			"parenttype": "Task",
			"parent": task,
			"kind": "Person",
			"paused_by": user,
			"resumed_on": ["is", "not set"],
		},
		pluck="name",
	):
		frappe.db.set_value(
			"Task Pause", name, {"resumed_on": now, "resumed_by": user}, update_modified=False
		)


def _open(task, user):
	return frappe.get_all(
		DOCTYPE, filters={"task": task, "user": user, "ended_on": ["is", "not set"]}, pluck="name"
	)


def _close(name, now, how):
	started = frappe.db.get_value(DOCTYPE, name, "started_on")
	hours = max(time_diff_in_seconds(now, started), 0) / 3600
	frappe.db.set_value(
		DOCTYPE, name, {"ended_on": now, "hours": flt(hours, 4), "ended_how": how}, update_modified=False
	)


def _publish(project):
	if project:
		frappe.publish_realtime("project_board_update", {"project": project}, after_commit=True)
