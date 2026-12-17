"""Expected salary of a task, worked out once while the task is still New.

When a billable task gets people and dates, each person is expected to work the whole task: the
working days between its dates (the person's holiday list) times the standard day times the hourly
rate. Nobody is split between tasks here — a person on several tasks is expected to finish one and
start the next. The result is saved on the task (`custom_expected_cost` rows and
`custom_expected_salary`) and stamped with `custom_expected_on`: it is a plan, never recalculated,
even if the people change later. Only a task in New status gets it.
"""

import json

import frappe
from frappe.utils import cint, flt, get_first_day, get_last_day, getdate, now_datetime

from erpnext.hr.salary_advance import _working_days, standard_day_hours
from erpnext.hr.salary_split import salary_parts_on
from erpnext.payroll_ua import overtime
from erpnext.projects.board import salary_cost


def on_task_update(doc, method=None):
	if doc.status == "New" and not doc.get("custom_expected_on"):
		freeze(doc.name)


def on_todo_update(doc, method=None):
	if doc.reference_type == "Task" and doc.status == "Open" and doc.reference_name:
		freeze(doc.reference_name)


def freeze(task):
	if not frappe.db.has_column("Task", "custom_expected_on"):
		return
	values = frappe.db.get_value(
		"Task",
		task,
		["status", "custom_is_billable", "custom_expected_on", "exp_start_date", "exp_end_date", "_assign"],
		as_dict=True,
	)
	if not values or values.status != "New" or values.custom_expected_on:
		return
	if not cint(values.custom_is_billable) or not values.exp_start_date or not values.exp_end_date:
		return
	users = json.loads(values._assign or "[]")
	if not users:
		return

	start, end = getdate(values.exp_start_date), getdate(values.exp_end_date)
	day_hours = standard_day_hours()
	rows = []
	for user in users:
		person = salary_cost._employee(user)
		if not person:
			continue
		holidays = person.holiday_list or frappe.get_cached_value(
			"Company", person.company, "default_holiday_list"
		)
		hours = _working_days(start, end, holidays) * day_hours
		official, cash = salary_parts_on(person.name, start)
		month_days = _working_days(get_first_day(start), get_last_day(start), holidays)
		rate = overtime.hour_rate(official, cash, month_days, day_hours)
		rows.append(
			{
				"user": user,
				"employee_name": person.employee_name,
				"hours": flt(hours, 2),
				"rate": rate,
				"amount": flt(hours * rate, 2),
			}
		)
	if not rows:
		return

	for idx, row in enumerate(rows, 1):
		frappe.get_doc(
			{
				"doctype": "Task Expected Cost",
				"parent": task,
				"parenttype": "Task",
				"parentfield": "custom_expected_cost",
				"idx": idx,
				**row,
			}
		).db_insert()
	frappe.db.set_value(
		"Task",
		task,
		{
			"custom_expected_salary": flt(sum(r["amount"] for r in rows), 2),
			"custom_expected_on": now_datetime(),
		},
		update_modified=False,
	)


def rows(tasks) -> list:
	"""Saved estimates as ledger rows; visible only to those who may see salaries."""
	if not tasks or not salary_cost.can_see() or not frappe.db.table_exists("Task Expected Cost"):
		return []
	out = []
	for row in frappe.get_all(
		"Task Expected Cost",
		filters={"parenttype": "Task", "parent": ["in", tasks]},
		fields=["parent", "user", "employee_name", "hours", "amount"],
	):
		on = frappe.db.get_value("Task", row.parent, "custom_expected_on")
		out.append(
			{
				"task": row.parent,
				"doctype": "Task Work Log",
				"name": None,
				"date": str(getdate(on)) if on else None,
				"amount": flt(row.amount, 2),
				"status": "Planned",
				"title": row.employee_name,
				"user": row.user,
				"hours": flt(row.hours, 2),
				"expected": 1,
			}
		)
	return out
