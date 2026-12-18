"""Project Board: a project's task tree on a timeline, with DoD, pauses, chat and spend."""

import json

import frappe
from frappe import _
from frappe.desk.form import assign_to
from frappe.utils import add_days, cint, getdate

from erpnext.projects.board import (
	availability,
	expenses,
	finance,
	involvement,
	pauses,
	spend,
	timing,
	work,
)

TASK_FIELDS = [
	"name",
	"project",
	"subject",
	"parent_task",
	"is_group",
	"lft",
	"rgt",
	"status",
	"priority",
	"exp_start_date",
	"exp_end_date",
	"act_start_date",
	"act_end_date",
	"completed_on",
	"modified",
	"progress",
	"custom_dod_total",
	"custom_dod_done",
	"custom_is_paused",
	"custom_is_billable",
	"custom_deadline",
	"custom_after_task",
	"_assign",
]
EDITABLE = (
	"subject",
	"status",
	"priority",
	"exp_start_date",
	"exp_end_date",
	"progress",
	"description",
	"custom_after_task",
	"custom_is_billable",
	"custom_hold_reason",
	"custom_hold_comment",
)


@frappe.whitelist()
def get_board(project: str):
	frappe.has_permission("Project", "read", project, throw=True)
	proj = frappe.db.get_value(
		"Project",
		project,
		[
			"name",
			"project_name",
			"company",
			"status",
			"expected_start_date",
			"expected_end_date",
			"percent_complete",
			"custom_is_billable",
		],
		as_dict=True,
	)
	tasks = frappe.get_list(
		"Task",
		filters={"project": project, "is_template": 0},
		fields=TASK_FIELDS,
		order_by="lft asc",
		limit_page_length=0,
	)
	names = [t.name for t in tasks]
	visible = set(names)
	children = {}
	for task in tasks:
		task.assignees = json.loads(task.pop("_assign") or "[]")
		if task.parent_task in visible:
			children.setdefault(task.parent_task, []).append(task.name)

	pause_rows = _pause_rows(names)
	calendar = timing.holiday_calendar(proj.company)
	factors = calendar["factors"]
	per_task_pauses = {}
	for row in pause_rows:
		row.hours = timing.pause_hours(row.paused_on, row.resumed_on, factors)
		if row.kind != "Person":
			per_task_pauses.setdefault(row.parent, []).append((row.paused_on, row.resumed_on))
	roots = [t.name for t in tasks if t.parent_task not in visible]
	project_row = frappe._dict(name="__project__", status="Open", parent_task=None)
	times = timing.measure(
		[*tasks, project_row], {**children, "__project__": roots}, per_task_pauses, factors
	)
	project_time = times.pop("__project__", None)
	# Amounts only with the PIN: otherwise no money is sent to the browser at all.
	finance_locked = finance.locked()
	spent = {} if finance_locked else spend.totals(names)
	unread = _unread(names)
	working = work.working_now(names)
	parent_of = {t.name: t.parent_task for t in tasks}
	# Subtasks the parent's Definition of Done waits for: they decide when the parent is complete.
	required = (
		{
			row.task
			for row in frappe.get_all(
				"Task DoD Item",
				filters={"parenttype": "Task", "parent": ["in", names], "task": ["in", names]},
				fields=["parent", "task"],
			)
			if parent_of.get(row.task) == row.parent
		}
		if names
		else set()
	)

	away = availability.unavailable(tasks)
	for task in tasks:
		task.unavailable = away.get(task.name, [])
		task.update(times.get(task.name) or {"work_hours": 0, "pause_hours": 0})
		task.spent = spent.get(task.name, 0)
		task.chat = unread.get(task.name) or {"total": 0, "unread": 0}
		task.in_parent_dod = 1 if task.name in required else 0
		task.working = working.get(task.name, [])

	dates = [getdate(d) for t in tasks for d in (t.exp_start_date, t.exp_end_date, t.act_start_date) if d]
	first = min([*dates, getdate()])
	last = max([*dates, getdate()])
	team = set(
		frappe.get_all("Project User", filters={"parent": project, "parenttype": "Project"}, pluck="user")
	)
	for task in tasks:
		team.update(task.assignees)
		team.update(task.working)

	return {
		"project": proj,
		"finance_locked": finance_locked,
		"can_unlock": finance.prompts(),
		"currency": frappe.get_cached_value("Company", proj.company, "default_currency")
		if proj.company
		else None,
		"tasks": tasks,
		"project_time": project_time,
		"dependencies": _dependencies(tasks),
		"pauses": pause_rows,
		"users": _users(team),
		"team": sorted(team),
		"holiday_list": calendar["name"],
		"holidays": [
			h for h in calendar.get("holidays", []) if str(first.year) <= h["date"][:4] <= str(last.year + 1)
		],
		"missing_holiday_years": timing.missing_years(calendar, first, last) if calendar["name"] else [],
		"can_create": frappe.has_permission("Task", "create"),
		"reasons": frappe.get_all(
			"Task Pause Reason", filters={"is_active": 1}, pluck="name", order_by="creation asc"
		),
	}


@frappe.whitelist()
def get_involvement(task: str):
	"""Per person: when they worked on the task, with what share of their time, and their pauses."""
	return involvement.for_task(task)


@frappe.whitelist()
def get_person_projects(user: str):
	"""Projects where the person has open assigned tasks, for the "all projects of this person" view."""
	rows = frappe.db.sql(
		"""
		select t.project, count(*) as tasks
		from `tabToDo` td join `tabTask` t on t.name = td.reference_name
		where td.reference_type = 'Task' and td.allocated_to = %(user)s and td.status = 'Open'
			and td.docstatus < 2 and t.project is not null and t.project != ''
			and t.status not in ('Completed', 'Cancelled') and t.is_template = 0
		group by t.project
		""",
		{"user": user},
		as_dict=True,
	)
	counts = {r.project: r.tasks for r in rows}
	if not counts:
		return []
	projects = frappe.get_list(
		"Project",
		filters={"name": ["in", list(counts)], "status": ["not in", ["Completed", "Cancelled"]]},
		fields=["name", "project_name"],
	)
	return sorted(({**p, "tasks": counts[p.name]} for p in projects), key=lambda p: p["name"])


@frappe.whitelist()
def get_projects():
	"""Every project the user can read, with its task and chat counts for the project list."""
	projects = frappe.get_list(
		"Project",
		fields=[
			"name",
			"project_name",
			"status",
			"percent_complete",
			"expected_start_date",
			"expected_end_date",
		],
		order_by="modified desc",
		limit_page_length=0,
	)
	if not projects:
		return []
	tasks = frappe.get_list(
		"Task",
		filters={"project": ["in", [p.name for p in projects]], "is_template": 0},
		fields=["name", "project", "status"],
		limit_page_length=0,
	)
	chats = _unread([t.name for t in tasks])
	stats = {}
	for t in tasks:
		s = stats.setdefault(t.project, {"tasks": 0, "open_tasks": 0, "chat_total": 0, "chat_unread": 0})
		s["tasks"] += 1
		s["open_tasks"] += 0 if t.status in ("Completed", "Cancelled") else 1
		c = chats.get(t.name) or {}
		s["chat_total"] += c.get("total", 0)
		s["chat_unread"] += c.get("unread", 0)
	empty = {"tasks": 0, "open_tasks": 0, "chat_total": 0, "chat_unread": 0}
	for p in projects:
		p.update(stats.get(p.name, empty))
	return projects


@frappe.whitelist()
def get_task(task: str):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("read")
	return {
		"name": doc.name,
		"subject": doc.subject,
		"status": doc.status,
		"priority": doc.priority,
		"progress": doc.progress,
		"description": doc.description,
		"exp_start_date": getdate(doc.exp_start_date) if doc.exp_start_date else None,
		"exp_end_date": getdate(doc.exp_end_date) if doc.exp_end_date else None,
		"custom_deadline": doc.get("custom_deadline"),
		"custom_after_task": doc.get("custom_after_task"),
		"custom_is_billable": cint(doc.get("custom_is_billable")),
		"is_group": doc.is_group,
		"parent_task": doc.parent_task,
		"project": doc.project,
		"assignees": json.loads(doc.get("_assign") or "[]"),
		"dod": [
			{
				"name": row.name,
				"kind": row.kind,
				"description": row.description,
				"task": row.task,
				"task_status": frappe.db.get_value("Task", row.task, "status") if row.task else None,
				"done": row.done,
				"done_by": row.done_by,
				"done_on": row.done_on,
			}
			for row in doc.get("custom_dod") or []
		],
		"can_write": doc.has_permission("write"),
		"work": work.summary(doc.name),
	}


@frappe.whitelist()
def get_ledger(tasks: str | list):
	if isinstance(tasks, str):
		tasks = json.loads(tasks)
	allowed = frappe.get_list(
		"Task", filters={"name": ["in", tasks or []]}, pluck="name", limit_page_length=0
	)
	if finance.locked():
		return spend.personal(allowed)
	return spend.mask(spend.ledger(allowed, expected=True))


@frappe.whitelist()
def create_task(
	project: str,
	subject: str,
	parent_task: str | None = None,
	exp_start_date: str | None = None,
	exp_end_date: str | None = None,
	assignees: str | list | None = None,
	description: str | None = None,
	after_previous: int = 0,
	after_task: str | None = None,
	billable: int | None = None,
):
	frappe.has_permission("Project", "read", project, throw=True)
	if after_task:
		if frappe.db.get_value("Task", after_task, "project") != project:
			frappe.throw(_("Task {0} belongs to another project").format(after_task))
		previous = after_task
	else:
		previous = _last_sibling(project, parent_task) if cint(after_previous) else None
	if parent_task:
		parent = frappe.get_doc("Task", parent_task)
		parent.check_permission("write")
		if parent.project != project:
			frappe.throw(_("Parent task belongs to another project"))
		if not parent.is_group:
			from erpnext.projects.board.dod import _ensure_can_become_group

			_ensure_can_become_group(parent)
			parent.is_group = 1
			parent.save()
	doc = frappe.get_doc(
		{
			"doctype": "Task",
			"subject": subject,
			"project": project,
			"parent_task": parent_task or None,
			"exp_start_date": exp_start_date or None,
			"exp_end_date": exp_end_date or exp_start_date or None,
			"description": description,
			"custom_after_task": previous,
			"custom_is_billable": cint(frappe.db.get_value("Project", project, "custom_is_billable"))
			if billable is None or billable == ""
			else cint(billable),
		}
	)
	doc.insert()
	_set_assignees(doc.name, assignees)
	return doc.name


@frappe.whitelist()
def update_task(task: str, values: str | dict, assignees: str | list | None = None):
	if isinstance(values, str):
		values = json.loads(values)
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	doc.update({key: values[key] for key in EDITABLE if key in values})
	doc.save()
	if assignees is not None:
		_set_assignees(task, assignees)
	return doc.name


@frappe.whitelist()
def reschedule(
	task: str, exp_start_date: str | None = None, exp_end_date: str | None = None, shift_days: int = 0
):
	shift_days = cint(shift_days)
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if shift_days:
		return _shift_subtree(doc, shift_days)
	if not exp_start_date or not exp_end_date:
		frappe.throw(_("Start and end dates are required"))
	doc.exp_start_date = exp_start_date
	doc.exp_end_date = exp_end_date
	doc.save()
	return {"moved": 1}


@frappe.whitelist()
def reschedule_many(changes: str | list):
	"""Save the dates staged in the board's edit mode, all or nothing: an error rolls back the request."""
	if isinstance(changes, str):
		changes = json.loads(changes)
	rows = [c for c in changes or [] if c.get("task")]
	for row in rows:
		if not row.get("exp_start_date") or not row.get("exp_end_date"):
			frappe.throw(_("Start and end dates are required"))
	lft = dict(
		frappe.get_all(
			"Task", filters={"name": ["in", [r["task"] for r in rows]]}, fields=["name", "lft"], as_list=True
		)
	)
	saved = 0
	for row in sorted(rows, key=lambda r: lft.get(r["task"]) or 0):
		doc = frappe.get_doc("Task", row["task"])
		doc.check_permission("write")
		doc.exp_start_date = row["exp_start_date"]
		doc.exp_end_date = row["exp_end_date"]
		doc.flags.ignore_recursion_check = True
		doc.save()
		saved += 1
	return {"saved": saved}


@frappe.whitelist()
def add_dod_item(
	task: str, description: str | None = None, kind: str = "Check", linked_task: str | None = None
):
	"""Add a checklist item, a new subtask, or (`linked_task`) an existing task that must be completed."""
	if kind not in ("Check", "Task"):
		frappe.throw(_("Unknown kind {0}").format(kind))
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if linked_task:
		if frappe.db.get_value("Task", linked_task, "parent_task") != doc.name:
			frappe.throw(_("Only a direct subtask of this task can be a Definition of Done item"))
		if any(row.task == linked_task for row in doc.get("custom_dod") or []):
			frappe.throw(_("This task is already in the Definition of Done"))
		frappe.has_permission("Task", "read", linked_task, throw=True)
		subject = frappe.db.get_value("Task", linked_task, "subject")
		doc.append("custom_dod", {"kind": "Task", "description": subject or linked_task, "task": linked_task})
		doc.save()
		return get_task(task)
	description = (description or "").strip()
	if not description:
		frappe.throw(_("Describe the item"))
	doc.append("custom_dod", {"kind": kind, "description": description})
	doc.save()
	return get_task(task)


@frappe.whitelist()
def set_dod_done(task: str, row: str, done: int):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	item = next((r for r in doc.get("custom_dod") or [] if r.name == row), None)
	if not item:
		frappe.throw(_("Item not found"))
	if item.kind == "Task":
		frappe.throw(_("A subtask item is done when its task is completed"))
	item.done = cint(done)
	doc.save()
	return get_task(task)


@frappe.whitelist()
def remove_dod_item(task: str, row: str, delete_task: int = 0):
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	item = next((r for r in doc.get("custom_dod") or [] if r.name == row), None)
	if not item:
		frappe.throw(_("Item not found"))
	linked = item.task
	doc.set("custom_dod", [r for r in doc.custom_dod if r.name != row])
	doc.save()
	if cint(delete_task) and linked:
		frappe.delete_doc("Task", linked)
	return get_task(task)


@frappe.whitelist()
def item_rate(item_code: str, task: str | None = None):
	company = frappe.db.get_value("Task", task, "company") if task else None
	return {
		"rate": expenses.item_rate(item_code, company),
		"uom": frappe.db.get_value("Item", item_code, "stock_uom"),
	}


@frappe.whitelist()
def add_expense(
	task: str,
	kind: str,
	qty: float,
	rate: float | None = None,
	item_code: str | None = None,
	description: str | None = None,
	planned: int = 0,
):
	expenses.add(task, kind, qty, rate, item_code, description, cint(planned))
	return {"ok": 1}


@frappe.whitelist()
def remove_expense(task: str, row: str):
	expenses.remove(task, row)
	return {"ok": 1}


@frappe.whitelist()
def link_invoice(task: str, invoice: str):
	expenses.link_invoice(task, invoice)
	return {"ok": 1}


@frappe.whitelist()
def pause_task(task: str, comment: str, reason_type: str | None = None):
	return pauses.pause(task, reason_type, comment)


@frappe.whitelist()
def resume_task(task: str):
	return pauses.resume(task)


def publish_update(doc, method=None):
	if doc.get("project"):
		frappe.publish_realtime("project_board_update", {"project": doc.project}, after_commit=True)


def _shift_subtree(doc, days):
	filters = {"lft": [">=", doc.lft], "rgt": ["<=", doc.rgt]} if doc.lft and doc.rgt else {"name": doc.name}
	nodes = frappe.get_all(
		"Task",
		filters=filters,
		fields=["name", "lft", "exp_start_date", "exp_end_date"],
		order_by="lft desc" if days < 0 else "lft asc",
	)
	moved = 0
	for node in nodes:
		if not node.exp_start_date and not node.exp_end_date:
			continue
		task = frappe.get_doc("Task", node.name)
		task.check_permission("write")
		if task.exp_start_date:
			task.exp_start_date = add_days(task.exp_start_date, days)
		if task.exp_end_date:
			task.exp_end_date = add_days(task.exp_end_date, days)
		task.flags.ignore_recursion_check = True
		task.save()
		moved += 1
	return {"moved": moved}


def _set_assignees(task, assignees):
	if assignees is None:
		return
	if isinstance(assignees, str):
		assignees = json.loads(assignees) if assignees.startswith("[") else [assignees]
	wanted = {u for u in assignees if u}
	current = set(json.loads(frappe.db.get_value("Task", task, "_assign") or "[]"))
	for user in current - wanted:
		assign_to.remove("Task", task, user)
	if wanted - current:
		assign_to.add({"assign_to": sorted(wanted - current), "doctype": "Task", "name": task})


def _pause_rows(names):
	if not names:
		return []
	return frappe.get_all(
		"Task Pause",
		filters={"parenttype": "Task", "parent": ["in", names]},
		fields=[
			"name",
			"parent",
			"paused_on",
			"resumed_on",
			"reason_type",
			"comment",
			"paused_by",
			"resumed_by",
			"source_task",
			"kind",
		],
		order_by="paused_on asc",
	)


def _dependencies(tasks):
	"""Finish-to-start links: plain `depends_on` rows (a group's rows are its children) and `Starts After`."""
	plain = [t.name for t in tasks if not t.is_group]
	rows = (
		frappe.get_all(
			"Task Depends On",
			filters={"parenttype": "Task", "parent": ["in", plain]},
			fields=["task as source", "parent as target"],
		)
		if plain
		else []
	)
	rows += [{"source": t.custom_after_task, "target": t.name} for t in tasks if t.get("custom_after_task")]
	unique = {}
	for row in rows:
		unique.setdefault((row["source"], row["target"]), row)
	return list(unique.values())


def _last_sibling(project, parent_task):
	rows = frappe.get_all(
		"Task",
		filters={"project": project, "parent_task": parent_task or ["is", "not set"]},
		fields=["name"],
		order_by="rgt desc",
		limit=1,
	)
	return rows[0].name if rows else None


def _users(users):
	if not users:
		return {}
	return {
		u.name: {"full_name": u.full_name, "user_image": u.user_image}
		for u in frappe.get_all(
			"User", filters={"name": ["in", list(users)]}, fields=["name", "full_name", "user_image"]
		)
	}


def _unread(names):
	if not names:
		return {}
	rows = frappe.db.sql(
		"""
		select t.reference_name as task,
			count(m.name) as total,
			sum(case when p.name is not null and m.sender != %(me)s
				and (p.last_read_on is null or m.creation > p.last_read_on) then 1 else 0 end) as unread
		from `tabChat Thread` t
		left join `tabChat Participant` p
			on p.parent = t.name and p.parenttype = 'Chat Thread' and p.user = %(me)s
		left join `tabChat Message` m on m.thread = t.name
		where t.reference_doctype = 'Task' and t.reference_name in %(names)s
		group by t.reference_name
		""",
		{"me": frappe.session.user, "names": tuple(names)},
		as_dict=True,
	)
	return {r.task: {"total": cint(r.total), "unread": cint(r.unread)} for r in rows}
