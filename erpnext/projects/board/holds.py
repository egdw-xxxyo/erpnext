"""A task held up as a whole: status Awaiting Info or Blocked.

Moving a task into one of these statuses needs a reason; it is written as an open `Task Pause`
row (kind "Status"), so the task shows as paused everywhere a pause shows, with the reason and
the pause time counted. Leaving the status closes that row. A person who stops working
(`Task Work Log`) and a task whose assignees are all on leave (`availability`) are separate
mechanisms.
"""

import frappe
from frappe import _
from frappe.utils import escape_html, now_datetime

HOLD = ("Awaiting Info", "Blocked")


def validate_task(doc, method=None):
	before = doc.get_doc_before_save()
	previous = before.status if before else None
	now = doc.status
	rows = doc.get("custom_pauses") or []

	if now in HOLD and previous != now:
		comment = (doc.get("custom_hold_comment") or "").strip()
		if not comment:
			frappe.throw(
				_("Say why the status is {0}: fill in the reason before saving").format(_(now)),
				title=_("Reason required"),
			)
		_close_status_rows(rows)
		reason = doc.get("custom_hold_reason")
		doc.append(
			"custom_pauses",
			{
				"paused_on": now_datetime(),
				"reason_type": reason,
				"comment": comment,
				"paused_by": frappe.session.user,
				"kind": "Status",
			},
		)
		doc.custom_hold_reason = None
		doc.custom_hold_comment = None
		prefix = f"{reason}: " if reason else ""
		doc.flags.hold_note = _("Status changed to {0}. {1}{2}").format(_(now), prefix, comment)
	elif now not in HOLD and previous in HOLD:
		_close_status_rows(rows)
		doc.flags.hold_note = _("Status changed to {0}: the task is no longer on hold").format(_(now))


def on_task_update(doc, method=None):
	note = doc.flags.get("hold_note")
	if not note:
		return
	doc.flags.hold_note = None
	doc.add_comment("Info", text=escape_html(note))
	from erpnext.projects.board import pauses

	pauses._post_to_chat(doc.name, note)


def _close_status_rows(rows):
	for row in rows:
		if row.get("kind") == "Status" and not row.resumed_on:
			row.resumed_on = now_datetime()
			row.resumed_by = frappe.session.user
