"""How much of their time each person gave a task, over time.

Built from the `Task Work Log` of the person across all their tasks: a stretch where they work only
on this task is 100 %, with two tasks at once 50 %, with three 33 % and so on. The log is never
rewritten, so earlier stretches keep the share they had when the work was done. Pauses a person
took on the task come from the Person pauses on the task.
"""

from itertools import pairwise

import frappe
from frappe.utils import add_days, flt, get_datetime, getdate, now_datetime

from erpnext.projects.board import paid_time


def for_task(task):
	frappe.has_permission("Task", "read", task, throw=True)
	now = now_datetime()
	logs = frappe.get_all(
		"Task Work Log",
		filters={"task": task},
		fields=["user", "started_on", "ended_on"],
		order_by="started_on",
	)
	assigned = frappe.parse_json(frappe.db.get_value("Task", task, "_assign") or "[]") or []
	users = list(dict.fromkeys([*(log.user for log in logs), *assigned]))
	info = {
		u.name: u
		for u in frappe.get_all(
			"User", filters={"name": ["in", users]}, fields=["name", "full_name", "user_image"]
		)
	}
	pauses = frappe.get_all(
		"Task Pause",
		filters={"parenttype": "Task", "parent": task, "kind": "Person"},
		fields=["paused_by", "paused_on", "resumed_on", "reason_type", "comment"],
		order_by="paused_on",
	)

	people, first, last = [], None, None
	for user in users:
		mine = [log for log in logs if log.user == user]
		segments = _segments(task, user, mine, now) if mine else []
		stops = [
			{
				"from": str(p.paused_on),
				"to": str(p.resumed_on or now),
				"open": not p.resumed_on,
				"reason": p.reason_type,
				"comment": p.comment,
			}
			for p in pauses
			if p.paused_by == user
		]
		for bit in [*segments, *stops]:
			first = min(first or bit["from"], bit["from"])
			last = max(last or bit["to"], bit["to"])
		u = info.get(user)
		people.append(
			{
				"user": user,
				"full_name": (u and u.full_name) or user,
				"user_image": u and u.user_image,
				"segments": segments,
				"pauses": stops,
				"off": _days_off(user, first_of(segments, stops), last_of(segments, stops)),
				# paid hours: never above what the Attendance Sheet allows per day
				"hours": flt(paid_time.user_hours(user, now).get(task, 0.0), 2),
			}
		)
	return {"from": first, "to": last, "now": str(now), "people": people}


def first_of(*lists):
	return min((b["from"] for bits in lists for b in bits), default=None)


def last_of(*lists):
	return max((b["to"] for bits in lists for b in bits), default=None)


def _days_off(user, start, end):
	"""Time the person is not at work, merged into stretches: whole days with no paid hours
	(day off, leave, absence) and, on worked days, the hours outside the workday window."""
	person = paid_time.employee_of(user)
	if not (person and start and end):
		return []
	first, last = getdate(start), getdate(end)
	calendar = paid_time.Calendar(person, first, last)
	out, day = [], first
	while day <= last:
		midnight = get_datetime(day)
		next_midnight = get_datetime(add_days(day, 1))
		if calendar.paid_hours(day)[0] <= 0:
			bits = [(midnight, next_midnight)]
		else:
			opens, closes = paid_time.workday_window(person, day)
			bits = [(midnight, midnight + opens), (midnight + closes, next_midnight)]
		for bit_from, bit_to in bits:
			if bit_to <= bit_from:
				continue
			if out and out[-1]["to"] == str(bit_from):
				out[-1]["to"] = str(bit_to)
			else:
				out.append({"from": str(bit_from), "to": str(bit_to)})
		day = add_days(day, 1)
	return out


def _segments(task, user, mine, now):
	lo = min(get_datetime(log.started_on) for log in mine)
	hi = max(get_datetime(log.ended_on or now) for log in mine)
	sessions = [
		(s.task, get_datetime(s.started_on), get_datetime(s.ended_on or now))
		for s in frappe.get_all(
			"Task Work Log",
			filters={"user": user, "started_on": ["<=", hi]},
			fields=["task", "started_on", "ended_on"],
		)
	]
	sessions = [s for s in sessions if s[2] >= lo]
	points = sorted({max(p, lo) for _t, a, b in sessions for p in (a, b)} | {lo, hi})
	out = []
	for a, b in pairwise(points):
		if b <= a:
			continue
		active = {t for t, x, y in sessions if x <= a and y >= b}
		if task not in active:
			continue
		n = len(active)
		if out and out[-1]["tasks"] == n and out[-1]["to"] == str(a):
			out[-1]["to"] = str(b)
			out[-1]["hours"] += (b - a).total_seconds() / 3600 / n
			continue
		out.append(
			{
				"from": str(a),
				"to": str(b),
				"tasks": n,
				"share": round(1 / n, 4),
				"hours": (b - a).total_seconds() / 3600 / n,
			}
		)
	for seg in out:
		seg["hours"] = flt(seg["hours"], 4)
	return out
