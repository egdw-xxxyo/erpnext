"""What the time people logged on a task cost in salary.

Input is the `Task Work Log` (who worked on which task, when) and the Attendance Sheet (how many
hours the person was at work that day). Only tasks and projects with the Billable checkbox
(`custom_is_billable`) take salary.

For one person and one day:

1. The paid hours of the day come from the sheet, like the salary sheets read it: a worked day
   (Present / Work From Home / Business Trip, or a working day with no mark and no leave) has the
   standard day length minus the shortfall plus the overtime. On a day off from the person's
   holiday list the whole worked day is paid at the double rate (`erpnext.payroll_ua.overtime`).
   Vacations, sick leaves and absences give no hours here: they are paid separately.
2. The day's pay is those hours at the hourly rate (salary in force ÷ working days of the month ÷
   standard day length) with the overtime rules applied, so an hour of the day costs pay ÷ hours.
3. The time logged on tasks is cut into stretches. In every stretch the person's time is split
   evenly between the billable tasks they were working on at that moment, so three tasks at once
   take a third each. A person cannot be paid for more hours than the sheet says they were at work:
   when the log is longer (a timer left running overnight), every task is scaled down evenly.
"""

import frappe
from frappe.utils import flt, get_datetime, get_first_day, get_last_day, now_datetime

from erpnext.hr.salary_advance import _working_days
from erpnext.hr.salary_split import salary_parts_on
from erpnext.payroll_ua import overtime
from erpnext.projects.board import paid_time

DOCTYPE = "Task Work Log"


def can_see() -> bool:
	"""Pay is private: the people who may read salary assignments may read what it costs a task."""
	return bool(frappe.has_permission("Salary Structure Assignment", "read"))


def rows(tasks) -> list:
	"""One row per (task, person): hours, salary and the last day worked."""
	tasks = list(dict.fromkeys(t for t in tasks or [] if t))
	if not tasks or not can_see() or not frappe.db.table_exists(DOCTYPE):
		return []

	logs = frappe.db.sql(
		"""
		select l.user, l.started_on, l.ended_on
		from `tabTask Work Log` l join `tabTask` t on t.name = l.task
		where l.task in %(tasks)s and t.custom_is_billable = 1
		""",
		{"tasks": tuple(tasks)},
		as_dict=True,
	)
	if not logs:
		return []

	now = now_datetime()
	span = {}
	for log in logs:
		first, last = span.get(log.user, (None, None))
		start, end = get_datetime(log.started_on), get_datetime(log.ended_on or now)
		span[log.user] = (min(first or start, start), max(last or end, end))

	result = {}
	for user, (first, last) in span.items():
		person = _employee(user)
		if not person:
			continue
		sessions = frappe.db.sql(
			"""
			select l.task, l.started_on, l.ended_on
			from `tabTask Work Log` l join `tabTask` t on t.name = l.task
			where l.user = %(user)s and t.custom_is_billable = 1
				and l.started_on <= %(to)s and (l.ended_on is null or l.ended_on >= %(from)s)
			""",
			{"user": user, "from": first, "to": last},
			as_dict=True,
		)
		for (task, day), (hours, amount) in _person_days(person, sessions, now).items():
			if task not in tasks:
				continue
			entry = result.setdefault(
				(task, user),
				frappe._dict(task=task, user=user, person=person, hours=0.0, amount=0.0, last=day),
			)
			entry.hours += hours
			entry.amount += amount
			entry.last = max(entry.last, day)

	out = []
	for entry in sorted(result.values(), key=lambda e: (str(e.last), e.task), reverse=True):
		amount = flt(entry.amount, 2)
		if not amount and not entry.hours:
			continue
		out.append(
			{
				"task": entry.task,
				"doctype": "Task Work Log",
				"name": None,
				"date": str(entry.last),
				"amount": amount,
				"status": None,
				"title": entry.person.employee_name,
				"user": entry.user,
				"employee": entry.person.name,
				"hours": flt(entry.hours, 2),
			}
		)
	return out


def _employee(user):
	return paid_time.employee_of(user)


def _person_days(person, sessions, now) -> dict:
	"""`{(task, day): (hours, salary)}` for one person."""
	by_day = paid_time.split_days(sessions, now)
	if not by_day:
		return {}

	days = sorted(by_day)
	calendar = _Calendar(person, days[0], days[-1])
	out = {}
	for day in days:
		paid_hours, pay = calendar.day(day)
		if paid_hours <= 0:
			continue
		shares = paid_time.weights(by_day[day])
		scale = paid_time.scale_for(paid_hours, sum(shares.values()))
		if not scale:
			continue
		for task, hours in shares.items():
			hours *= scale
			out[(task, day)] = (hours, pay / paid_hours * hours)
	return out


class _Calendar(paid_time.Calendar):
	"""Paid hours and pay of one person, day by day, from the Attendance Sheet."""

	def __init__(self, person, start, end):
		super().__init__(person, start, end)
		self.rates = {}

	def rate(self, day):
		key = (day.year, day.month)
		if key not in self.rates:
			first, last = get_first_day(day), get_last_day(day)
			official, cash = salary_parts_on(self.person.name, last)
			self.rates[key] = overtime.hour_rate(
				official, cash, _working_days(first, last, self.holiday_list), self.day_hours
			)
		return self.rates[key]

	def day(self, day):
		"""(paid hours, pay) of the day; (0, 0) when the person was not at work."""
		hours, holiday = self.paid_hours(day)
		if hours <= 0:
			return 0.0, 0.0
		rate = self.rate(day)
		return hours, rate * (overtime.HOLIDAY_MULTIPLIER if holiday else 1) * hours
