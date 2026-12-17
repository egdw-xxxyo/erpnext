"""Tasks nobody can work on today: every person assigned is on leave or sick.

Not a pause row: it follows the Attendance Sheet and leaves by itself when someone is back. The
board shows such a task as paused with the people and their reasons. Days off from the person's
holiday list do not count (everyone is off then), and a person without an Employee record is
treated as available, since there is nothing to say otherwise.
"""

import frappe
from frappe.utils import getdate

from erpnext.hr.salary_advance import _holiday_dates, _holiday_list
from erpnext.projects.board.dod import CLOSED

OFF_STATUSES = ("On Leave", "Sick Leave")


def unavailable(tasks, today=None) -> dict:
	"""`{task: [{user, employee_name, reason, until}]}` for tasks whose assignees are all away."""
	today = getdate(today)
	candidates = {
		t.name: t.assignees
		for t in tasks
		if t.assignees
		and t.status not in CLOSED
		and (t.status == "In Progress" or (t.exp_start_date and getdate(t.exp_start_date) <= today))
	}
	if not candidates:
		return {}

	users = {u for assignees in candidates.values() for u in assignees}
	people = {
		row.user_id: row
		for row in frappe.get_all(
			"Employee",
			filters={"user_id": ["in", list(users)], "status": "Active"},
			fields=["name", "user_id", "employee_name", "company", "holiday_list"],
		)
	}
	away = _away(people, today)

	result = {}
	for task, assignees in candidates.items():
		entries = [away.get(u) for u in assignees]
		if all(entries):
			result[task] = [{**entry, "user": user} for user, entry in zip(assignees, entries, strict=True)]
	return result


def _away(people, today) -> dict:
	"""`{user: {employee_name, reason, until}}` for the people off work today."""
	if not people:
		return {}
	by_employee = {p.name: p for p in people.values()}
	names = list(by_employee)

	reasons = {}
	for row in frappe.get_all(
		"Attendance",
		filters={
			"docstatus": 1,
			"employee": ["in", names],
			"attendance_date": today,
			"status": ["in", OFF_STATUSES],
		},
		fields=["employee", "status", "leave_type"],
	):
		reasons[row.employee] = {"reason": row.leave_type or row.status, "until": None}
	for row in frappe.get_all(
		"Leave Application",
		filters={
			"docstatus": 1,
			"status": "Approved",
			"employee": ["in", names],
			"from_date": ["<=", today],
			"to_date": [">=", today],
		},
		fields=["employee", "leave_type", "to_date"],
	):
		reasons[row.employee] = {"reason": row.leave_type, "until": str(row.to_date)}

	cache = {}
	away = {}
	for employee, why in reasons.items():
		person = by_employee[employee]
		if today in _holiday_dates(_holiday_list(person, person.company), today, today, cache):
			continue
		away[person.user_id] = {"employee_name": person.employee_name, **why}
	return away
