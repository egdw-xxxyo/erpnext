"""Work and pause time of tasks, in working hours of the company's default Holiday List.

A day in the list counts 0 (holiday or weekly off) or half (`is_half_day`); every other day
counts in full, and a full day is the standard working day of HR Settings (eight hours by default),
not twenty-four: the hours of a task are spread over the calendar day and scaled to it. A year the list has no rows for counts as plain calendar days and is reported
back so the board can say the list is not configured for it.

A task is active from its actual start (fallback: expected start once it has passed) until it
was completed, or until now. Pause rows cut paused time out of that window. A group is measured
over its subtree: it works while any active leaf works, and it is paused while every active
leaf is paused.
"""

from bisect import bisect_left, bisect_right
from datetime import datetime, time, timedelta

import frappe
from frappe.utils import get_datetime, getdate, now_datetime

from erpnext.hr.holiday_lists import lists_for
from erpnext.hr.salary_advance import standard_day_hours

CLOSED = ("Completed", "Cancelled")


def holiday_calendar(company):
	holiday_list = frappe.get_cached_value("Company", company, "default_holiday_list") if company else None
	factors = {}
	years = set()
	if not holiday_list:
		return {"name": None, "factors": factors, "years": years}
	fields = ["holiday_date", "weekly_off", "description"]
	has_half = frappe.db.has_column("Holiday", "is_half_day")
	if has_half:
		fields.append("is_half_day")
	rows = frappe.get_all(
		"Holiday",
		filters={"parent": ["in", lists_for(holiday_list)], "parenttype": "Holiday List"},
		fields=fields,
		order_by="holiday_date asc",
	)
	holidays = []
	for row in rows:
		day = getdate(row.holiday_date)
		half = has_half and row.get("is_half_day")
		factors[day] = 0.5 if half else 0.0
		years.add(day.year)
		holidays.append(
			{
				"date": str(day),
				"description": row.description,
				"weekly_off": row.weekly_off,
				"half": 1 if half else 0,
			}
		)
	return {"name": holiday_list, "factors": factors, "years": years, "holidays": holidays}


def working_hours(start, end, factors):
	if not start or not end or end <= start:
		return 0.0
	total = 0.0
	current = start
	scale = standard_day_hours() / 24
	while current < end:
		next_day = datetime.combine(current.date() + timedelta(days=1), time.min)
		segment_end = min(next_day, end)
		total += (segment_end - current).total_seconds() / 3600 * scale * factors.get(current.date(), 1.0)
		current = segment_end
	return total


def task_window(task, now):
	if task.get("status") == "New":
		return None
	start = task.get("act_start_date")
	if not start and task.get("exp_start_date") and getdate(task.exp_start_date) <= now.date():
		start = task.exp_start_date
	if not start:
		return None
	start = datetime.combine(getdate(start), time.min)
	if task.status == "Completed":
		finished = task.get("completed_on") or task.get("act_end_date") or task.get("modified")
		end = min(datetime.combine(getdate(finished) + timedelta(days=1), time.min), now)
	elif task.status == "Cancelled":
		end = min(get_datetime(task.get("modified")), now)
	else:
		end = now
	return (start, end) if end > start else None


def measure(tasks, children, pauses, factors):
	"""Own/subtree work and pause hours per task.

	`tasks`: rows with name, status, dates; `children`: name → child names;
	`pauses`: task → list of (paused_on, resumed_on|None)."""
	now = now_datetime()
	windows = {}
	intervals = {}
	for task in tasks:
		window = task_window(task, now)
		if not window:
			continue
		windows[task.name] = window
		clipped = []
		for paused_on, resumed_on in pauses.get(task.name, []):
			a = max(get_datetime(paused_on), window[0])
			b = min(get_datetime(resumed_on) if resumed_on else now, window[1])
			if b > a:
				clipped.append((a, b))
		intervals[task.name] = _merge(clipped)

	points = sorted(
		{p for w in windows.values() for p in w}
		| {p for spans in intervals.values() for s in spans for p in s}
	)
	hours = [working_hours(points[i], points[i + 1], factors) for i in range(len(points) - 1)]

	def bits(spans):
		value = 0
		for a, b in spans:
			lo, hi = bisect_left(points, a), bisect_right(points, b) - 1
			if hi > lo:
				value |= ((1 << (hi - lo)) - 1) << lo
		return value

	active = {}
	working = {}
	for name, window in windows.items():
		active[name] = bits([window])
		working[name] = active[name] & ~bits(intervals[name])

	result = {}

	def visit(name):
		kids = children.get(name) or []
		if kids:
			act = wrk = 0
			for kid in kids:
				ka, kw = visit(kid)
				act |= ka
				wrk |= kw
		else:
			act, wrk = active.get(name, 0), working.get(name, 0)
		result[name] = {
			"work_hours": round(_sum_bits(wrk, hours), 2),
			"pause_hours": round(_sum_bits(act & ~wrk, hours), 2),
		}
		return act, wrk

	child_names = {kid for kids in children.values() for kid in kids}
	for task in tasks:
		if task.name not in child_names:
			visit(task.name)
	for task in tasks:
		if task.name not in result:
			visit(task.name)
	return result


def pause_hours(paused_on, resumed_on, factors):
	return round(
		working_hours(
			get_datetime(paused_on), get_datetime(resumed_on) if resumed_on else now_datetime(), factors
		),
		2,
	)


def missing_years(calendar, first, last):
	if not first or not last:
		return []
	return [y for y in range(getdate(first).year, getdate(last).year + 1) if y not in calendar["years"]]


def _merge(spans):
	merged = []
	for a, b in sorted(spans):
		if merged and a <= merged[-1][1]:
			merged[-1] = (merged[-1][0], max(merged[-1][1], b))
		else:
			merged.append((a, b))
	return merged


def _sum_bits(value, hours):
	total = 0.0
	index = 0
	while value:
		if value & 1:
			total += hours[index]
		value >>= 1
		index += 1
	return total
