"""Hours a person was paid to be at work, from the Attendance Sheet.

A worked day (Present / Work From Home / Business Trip, or a working day with no mark and no leave)
has the standard day length (HR Settings → Standard Working Hours, eight by default) minus the
shortfall plus the overtime. On a day off from the person's holiday list the whole worked day plus
the overtime counts. Vacations, sick leaves and absences give none.

Time logged on tasks never counts for more than that: a person with a two-hour shortfall has six
hours that day, however long the timer ran. `salary_cost` prices these hours; the Work Time tab and
the involvement chart show them.
"""

from itertools import pairwise

import frappe
from frappe.utils import add_days, flt, get_datetime, get_first_day, get_last_day, getdate, to_timedelta

from erpnext.hr.salary_advance import _holiday_dates, _holiday_list, standard_day_hours
from erpnext.payroll_ua import overtime
from erpnext.payroll_ua.page.attendance_sheet.attendance_sheet import get_attendance_map, get_leave_map

SECONDS = 3600.0


def employee_of(user):
	return frappe.db.get_value(
		"Employee",
		{"user_id": user, "status": ["in", ["Active", "Left"]]},
		["name", "employee_name", "company", "holiday_list", "default_shift"],
		as_dict=True,
	)


class Calendar:
	"""Paid hours of one person, day by day."""

	def __init__(self, person, start, end):
		self.person = person
		self.day_hours = standard_day_hours()
		self.attendance = get_attendance_map([person.name], getdate(start), getdate(end)).get(person.name, {})
		self.leaves = get_leave_map([person.name], getdate(start), getdate(end)).get(person.name, {})
		self.holiday_list = _holiday_list(person, person.company)
		self.holidays = _holiday_dates(self.holiday_list, get_first_day(start), get_last_day(end), {})

	def paid_hours(self, day):
		"""(hours, on a holiday); (0, False) when the person was not at work."""
		entry = self.attendance.get(day)
		holiday = day in self.holidays
		if entry:
			if entry.status not in overtime.WORKED_STATUSES:
				return 0.0, False
			extra, short = flt(entry.overtime_hours), flt(entry.shortfall_hours)
		elif holiday or day in self.leaves:
			return 0.0, False
		else:
			extra, short = 0.0, 0.0

		if holiday:
			return self.day_hours + extra, True
		return max(self.day_hours - short + extra, 0.0), False


def workday_window(person=None, day=None):
	"""(start, end) of the working day as `timedelta`s from midnight.

	The person's Shift Assignment for that day, else their default shift, else the company-wide window
	in HR Settings (9:00-18:00 by default)."""
	shift = None
	if person and day:
		rows = frappe.db.sql(
			"""
			select shift_type from `tabShift Assignment`
			where employee = %s and docstatus = 1 and status = 'Active'
				and start_date <= %s and (end_date is null or end_date >= %s)
			order by start_date desc limit 1
			""",
			(person.name, day, day),
		)
		shift = rows[0][0] if rows else None
	shift = shift or (person and person.get("default_shift"))
	if shift:
		start, end = frappe.db.get_value("Shift Type", shift, ["start_time", "end_time"]) or (None, None)
		if start and end and to_timedelta(end) > to_timedelta(start):
			return to_timedelta(start), to_timedelta(end)
	start = frappe.db.get_single_value("HR Settings", "custom_workday_start") or "09:00:00"
	end = frappe.db.get_single_value("HR Settings", "custom_workday_end") or "18:00:00"
	return to_timedelta(start), to_timedelta(end)


def split_days(sessions, now) -> dict:
	"""`{day: [(task, from, to)]}`: every stretch cut at midnight."""
	by_day = {}
	for s in sessions:
		start, end = get_datetime(s.started_on), get_datetime(s.ended_on or now)
		day = start.date()
		while day <= end.date():
			lo = max(start, get_datetime(day))
			hi = min(end, get_datetime(add_days(day, 1)))
			if hi > lo:
				by_day.setdefault(day, []).append((s.task, lo, hi))
			day = add_days(day, 1)
	return by_day


def weights(stretches) -> dict:
	"""Hours per task: each moment is shared evenly by the tasks running at that moment."""
	points = sorted({p for _t, lo, hi in stretches for p in (lo, hi)})
	result = {}
	for lo, hi in pairwise(points):
		active = {t for t, a, b in stretches if a <= lo and b >= hi}
		if not active:
			continue
		share = (hi - lo).total_seconds() / SECONDS / len(active)
		for task in active:
			result[task] = result.get(task, 0.0) + share
	return result


def scale_for(paid_hours, tracked) -> float:
	return min(1.0, paid_hours / tracked) if tracked > 0 else 0.0


def person_hours(person, sessions, now) -> dict:
	"""`{(task, day): hours}` of one person, never above the hours the Attendance Sheet allows."""
	by_day = split_days(sessions, now)
	if not by_day:
		return {}
	days = sorted(by_day)
	calendar = Calendar(person, days[0], days[-1])
	out = {}
	for day in days:
		paid, _holiday = calendar.paid_hours(day)
		if paid <= 0:
			continue
		shares = weights(by_day[day])
		scale = scale_for(paid, sum(shares.values()))
		for task, hours in shares.items():
			out[(task, day)] = hours * scale
	return out


def user_hours(user, now) -> dict:
	"""`{task: hours}` of one user over all their tasks, capped by the Attendance Sheet.

	A user without an Employee record has no sheet: their logged time is taken as it is."""
	sessions = frappe.get_all(
		"Task Work Log", filters={"user": user}, fields=["task", "started_on", "ended_on", "hours"]
	)
	if not sessions:
		return {}
	person = employee_of(user)
	if not person:
		out = {}
		for s in sessions:
			hours = (
				flt(s.hours)
				if s.ended_on
				else (get_datetime(now) - get_datetime(s.started_on)).total_seconds() / SECONDS
			)
			out[s.task] = out.get(s.task, 0.0) + hours
		return out
	out = {}
	for (task, _day), hours in person_hours(person, sessions, now).items():
		out[task] = out.get(task, 0.0) + hours
	return out
