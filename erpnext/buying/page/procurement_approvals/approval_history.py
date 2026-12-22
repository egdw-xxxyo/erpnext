import re
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import strip_html

from erpnext.accounts import payment_request_approval
from erpnext.buying import procurement_final_approval

DEPARTMENT = "Перевірка підрозділу"
FINAL = procurement_final_approval.FINAL_APPROVAL_STATE
TREASURY = payment_request_approval.TREASURY
APPROVED = "Погоджено"
POSTED = "Проведено"
REWORK = "Потребує доопрацювання"
REJECTED = "Відхилено"
HISTORY_STATES = {"rejected": (REJECTED,), "rework": (REWORK,), "approved": (APPROVED, POSTED)}
FORWARD = {
	DEPARTMENT: {FINAL, TREASURY, APPROVED},
	FINAL: {TREASURY, APPROVED},
	TREASURY: {APPROVED},
}
ROUTE_STATES = {"Чернетка", POSTED, REJECTED, REWORK, APPROVED, *FORWARD}

VOTE_TEXTS = (
	"{0} recorded CEO approval {1}/{2}.",
	"{0} recorded CEO approval {1}/{2} as the document creator.",
	"CEO approval recorded: {0}/{1}.",
	"Administrator completed CEO approval without the remaining CEO votes.",
)


def get_activities(doctype, documents):
	if not documents:
		return {}
	reference = {"reference_doctype": doctype, "reference_name": ["in", list(documents)]}
	actions = defaultdict(list)
	for row in frappe.get_all(
		"Workflow Action",
		filters={**reference, "status": "Completed", "completed_by": ["is", "set"]},
		fields=["name", "reference_name", "workflow_state", "completed_by", "modified"],
		order_by="modified asc, name asc",
	):
		actions[row.reference_name].append(row)

	comments = defaultdict(list)
	for row in frappe.get_all(
		"Comment",
		filters={**reference, "comment_type": ["in", ["Workflow", "Comment"]]},
		fields=["reference_name", "comment_type", "content", "comment_email", "creation", "owner"],
		order_by="creation asc, name asc",
	):
		comments[row.reference_name].append(row)

	return {name: _activity(doc, actions[name], comments[name]) for name, doc in documents.items()}


def _activity(doc, actions, comments):
	events = []
	previous_state = None
	previous_at = None
	last_final_entry = None
	last_final_exit = None
	used_actions = set()
	action_index = 0
	for comment in comments:
		if comment.comment_type != "Workflow":
			continue
		state = strip_html(comment.content or "").strip()
		if state not in ROUTE_STATES:
			continue
		completed = None
		while action_index < len(actions) and actions[action_index].modified <= comment.creation:
			candidate = actions[action_index]
			action_index += 1
			if (
				(not previous_at or candidate.modified >= previous_at)
				and candidate.workflow_state != state
				and (not previous_state or candidate.workflow_state == previous_state)
			):
				completed = candidate
		stage = previous_state or (completed.workflow_state if completed else None)
		actor = completed.completed_by if completed else comment.owner
		if completed:
			used_actions.add(completed.name)
		if state == FINAL:
			last_final_entry, last_final_exit = comment.creation, None
		elif stage == FINAL:
			last_final_exit = comment.creation
		events.append(
			{
				"stage": stage,
				"state": state,
				"actor": actor,
				"at": comment.creation,
				"approved": state in FORWARD.get(stage, ()),
			}
		)
		previous_state, previous_at = state, comment.creation

	# Workflow Actions can survive when old timeline comments are absent.
	for action in actions:
		if action.name in used_actions:
			continue
		events.append(
			{
				"stage": action.workflow_state,
				"state": None,
				"actor": action.completed_by,
				"at": action.modified,
				"approved": False,
			}
		)

	represented = {
		event["actor"]
		for event in events
		if event["stage"] == FINAL
		and event["approved"]
		and (not last_final_entry or event["at"] >= last_final_entry)
	}
	votes = (
		payment_request_approval.votes(doc)
		if doc.doctype == "Payment Request"
		else procurement_final_approval.get_document_approved_users(doc)
	)
	for user in set(votes) - represented:
		dates = [
			row.creation
			for row in comments
			if row.comment_type == "Comment"
			and (row.comment_email or row.owner) == user
			and (not last_final_entry or row.creation >= last_final_entry)
			and (not last_final_exit or row.creation <= last_final_exit)
			and _is_vote_comment(row.content)
		]
		events.append(
			{"stage": FINAL, "state": None, "actor": user, "at": max(dates, default=None), "approved": True}
		)
	return sorted(events, key=lambda event: (event["at"] is None, event["at"], event["actor"] or ""))


def _is_vote_comment(content):
	plain = strip_html(content or "").strip()
	for template in VOTE_TEXTS:
		for label in {template, _(template), _(template, lang="uk")}:
			pattern = re.escape(label)
			for token in ("0", "1", "2"):
				replacement = ".+" if token == "0" and label.startswith("{0}") and "{2}" in label else r"\d+"
				pattern = pattern.replace(re.escape("{" + token + "}"), replacement)
			if re.fullmatch(pattern, plain):
				return True
	return False
