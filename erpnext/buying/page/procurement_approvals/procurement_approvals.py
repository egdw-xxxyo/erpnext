from collections import Counter, defaultdict
from decimal import Decimal
from functools import reduce

import frappe
from frappe import _
from frappe.model.workflow import get_transitions, has_approval_access
from frappe.query_builder.functions import Count
from frappe.query_builder.terms import ParameterizedValueWrapper
from frappe.utils import getdate, nowdate

from erpnext.accounts import payment_request_approval
from erpnext.accounts.payment_workflow_reason import REASON_FIELD as PAYMENT_REASON_FIELD
from erpnext.accounts.payment_workflow_reason import apply_workflow
from erpnext.buying.order_justification import FIELD as JUSTIFICATION_FIELD
from erpnext.buying.page.procurement_approvals.approval_history import (
	APPROVED,
	HISTORY_STATES,
	get_activities,
)
from erpnext.buying.procurement_final_approval import (
	APPROVAL_USER_FIELDS,
	FINAL_APPROVAL_STATE,
	FINAL_APPROVER_ROLE,
	SNAPSHOT_FIELD,
	VOTES_FIELD,
	get_document_approved_users,
	get_document_final_approvers,
	has_administrator_approval,
)
from erpnext.buying.procurement_workflow import DEPARTMENT_HEAD_ROLE
from erpnext.buying.procurement_workflow_reason import REASON_FIELD, REJECT_ACTION, RETURN_ACTION

CPO = "Consolidated Purchase Order"
PAYMENT_REQUEST = "Payment Request"
RECURRING = "Recurring Purchase"
DOCTYPES = (CPO, PAYMENT_REQUEST, RECURRING)
DEPARTMENT_STATE = "Перевірка підрозділу"
STAGE_ROLES = {DEPARTMENT_STATE: DEPARTMENT_HEAD_ROLE, FINAL_APPROVAL_STATE: FINAL_APPROVER_ROLE}
DECISIONS = (REJECT_ACTION, RETURN_ACTION, "Погодити")
ACTION_DOCTYPE = "Workflow Action"
PREVIEW_LIMIT = 4
HISTORY_PAGE_SIZES = (10, 20, 50, 100)


@frappe.whitelist(methods=["GET"])
def get_queue():
	return [
		_card(doc, approval.name, unseen, allowed) | {"queued_at": approval.creation}
		for doc, approval, unseen, allowed in _pending_approvals()
	]


@frappe.whitelist(methods=["GET"])
def get_unseen_count():
	return sum(1 for _ in _pending_approvals(unseen_only=True))


def _pending_approvals(unseen_only=False):
	user = frappe.session.user
	roles = _check_access()
	states = [state for state, role in STAGE_ROLES.items() if role in roles or user == "Administrator"]
	actions = frappe.get_all(
		ACTION_DOCTYPE,
		filters={
			"status": "Open",
			"reference_doctype": ["in", DOCTYPES],
			"workflow_state": ["in", states],
		},
		fields=["name", "reference_doctype", "reference_name", "workflow_state", "creation"],
		order_by="creation desc, name desc",
	)
	if not actions:
		return
	viewed = set(
		frappe.get_all(
			"View Log",
			filters={
				"reference_doctype": ACTION_DOCTYPE,
				"reference_name": ["in", [action.name for action in actions]],
				"viewed_by": user,
			},
			pluck="reference_name",
		)
	)
	listed = set()
	for action in actions:
		key = (action.reference_doctype, action.reference_name, action.workflow_state)
		if key in listed:
			continue
		listed.add(key)
		unseen = action.name not in viewed
		if unseen_only and not unseen:
			continue
		doc = _read_doc(action.reference_doctype, action.reference_name)
		if not doc or doc.workflow_state != action.workflow_state:
			continue
		allowed = _decisions(doc, roles)
		if not allowed:
			continue
		yield doc, action, unseen, allowed


@frappe.whitelist(methods=["GET"])
def get_history(status: str, page: int = 1, page_size: int = HISTORY_PAGE_SIZES[0]):
	_check_access()
	if status not in HISTORY_STATES:
		frappe.throw(_("Select an approval history status."))
	if page_size not in HISTORY_PAGE_SIZES:
		page_size = HISTORY_PAGE_SIZES[0]
	queries = []
	for doctype in DOCTYPES:
		query = _history_query(doctype, status, ["name", "modified"], run=False, limit=0)
		if query:
			queries.append(query.select(ParameterizedValueWrapper(doctype).as_("doctype")))

	total = 0
	references = []
	if queries:
		history = reduce(lambda left, right: left.union_all(right), queries).as_("approval_history")
		# Use the same permission-filtered rows for the count and for navigation.
		total = frappe.qb.from_(history).select(Count("*")).run()[0][0]
		total_pages = (total + page_size - 1) // page_size
		page = min(max(1, page), max(1, total_pages))
		references = (
			frappe.qb.from_(history)
			.select(history.name, history.doctype)
			.orderby(history.modified, history.name, history.doctype, order=frappe.qb.desc)
			.limit(page_size)
			.offset((page - 1) * page_size)
			.run(as_dict=True)
		)
	else:
		page, total_pages = 1, 0

	cards = []
	docs = defaultdict(dict)
	for row in references:
		doc = _read_doc(row.doctype, row.name)
		if doc and doc.workflow_state in HISTORY_STATES[status] and doc.docstatus != 2:
			docs[row.doctype][row.name] = doc
			cards.append(_card(doc, None, False, []) | {"state": doc.workflow_state})

	activities = {doctype: get_activities(doctype, documents) for doctype, documents in docs.items()}
	for card in cards:
		card["activity"] = [
			event | {"actor": _full_name(event["actor"])}
			for event in activities[card["doctype"]][card["name"]]
		]
	return {
		"cards": cards,
		"page": page,
		"page_size": page_size,
		"page_sizes": HISTORY_PAGE_SIZES,
		"total": total,
		"total_pages": total_pages,
	}


@frappe.whitelist(methods=["GET"])
def get_statistics(year: int | None = None):
	_check_access()
	counts = Counter()
	amounts = defaultdict(Decimal)
	totals = defaultdict(Decimal)
	approvals = defaultdict(Counter)
	current_year = getdate(nowdate()).year
	first_year = current_year - 1
	monthly_counts = defaultdict(Counter)
	monthly_amounts = defaultdict(lambda: defaultdict(Decimal))
	monthly_totals = defaultdict(lambda: defaultdict(Decimal))
	monthly_approvals = defaultdict(lambda: defaultdict(Counter))
	missing_dates = 0
	for doctype in DOCTYPES:
		final_fields = (
			[payment_request_approval.SNAPSHOT, payment_request_approval.VOTES]
			if doctype == PAYMENT_REQUEST
			else [SNAPSHOT_FIELD, VOTES_FIELD, *APPROVAL_USER_FIELDS]
		)
		fields = ["name", "currency", "grand_total", *final_fields]
		start = 0
		while rows := _history_query(doctype, "approved", fields, start=start, page_length=100):
			activities = get_activities(
				doctype, {row.name: frappe._dict(row, doctype=doctype) for row in rows}
			)
			for row in rows:
				events = activities[row.name]
				approved_at = next(
					(event["at"] for event in reversed(events) if event["state"] == APPROVED), None
				)
				month = None
				if not approved_at:
					missing_dates += 1
				elif approved_at.year <= current_year:
					month = approved_at.strftime("%Y-%m")
					monthly_counts[month][doctype] += 1
					first_year = min(first_year, approved_at.year)
				counts[doctype] += 1
				if row.currency and row.grand_total is not None:
					amount = Decimal(str(row.grand_total))
					amounts[doctype, row.currency] += amount
					totals[row.currency] += amount
					if month:
						monthly_amounts[month][doctype, row.currency] += amount
						monthly_totals[month][row.currency] += amount
				for user in {event["actor"] for event in events if event["approved"] and event["actor"]}:
					approvals[user][doctype] += 1
					if month:
						monthly_approvals[month][user][doctype] += 1
			if len(rows) < 100:
				break
			start += len(rows)

	year = min(max(year if year is not None else current_year, first_year), current_year)
	months = [f"{year:04d}-{number:02d}" for number in range(1, 13)]
	approver_names = {user: _full_name(user) for user in approvals}
	return {
		"total": counts.total(),
		"amounts": _currency_amounts(totals),
		"by_type": _type_statistics(counts, amounts),
		"year": year,
		"first_year": first_year,
		"last_year": current_year,
		"by_month": [
			{
				"month": month,
				"total": monthly_counts[month].total(),
				"amounts": _currency_amounts(monthly_totals[month]),
				"by_type": _type_statistics(monthly_counts[month], monthly_amounts[month]),
				"by_approver": _approver_statistics(monthly_approvals[month], approver_names),
			}
			for month in months
		],
		"missing_approval_dates": missing_dates,
		"by_approver": _approver_statistics(approvals, approver_names),
	}


def _approver_statistics(approvals, names):
	return [
		{"name": names[user], "total": entries.total(), "counts": entries}
		for user, entries in sorted(approvals.items(), key=lambda item: (-item[1].total(), item[0]))
	]


def _currency_amounts(totals):
	return [{"currency": currency, "amount": amount} for currency, amount in sorted(totals.items())]


def _type_statistics(counts, amounts):
	return [
		{
			"doctype": doctype,
			"count": counts[doctype],
			"amounts": _currency_amounts(
				{currency: amount for (group, currency), amount in amounts.items() if group == doctype}
			),
		}
		for doctype in DOCTYPES
	]


def _history_query(doctype, status, fields, **options):
	try:
		return frappe.get_list(
			doctype,
			filters={
				"workflow_state": ["in", HISTORY_STATES[status]],
				"docstatus": ["!=", 2],
			},
			fields=fields,
			order_by="modified desc, name desc",
			**options,
		)
	except frappe.PermissionError:
		frappe.clear_last_message()
		return []


@frappe.whitelist(methods=["POST"])
def view_approval(approval: str, with_items: bool = True):
	# Lock the pending event before checking the log, so two tabs record a single view.
	action, doc, _allowed = _get_pending(approval, for_update=True)
	view = {
		"reference_doctype": ACTION_DOCTYPE,
		"reference_name": action.name,
		"viewed_by": frappe.session.user,
	}
	if not frappe.db.exists("View Log", view):
		frappe.get_doc({"doctype": "View Log", **view}).insert(ignore_permissions=True)
	if not with_items:
		return
	doc.apply_fieldlevel_read_permissions()
	return _items(_payment_source(doc) if doc.doctype == PAYMENT_REQUEST else doc)


@frappe.whitelist(methods=["POST"])
def decide(approval: str, action: str, reason: str = ""):
	_event, doc, allowed = _get_pending(approval, for_update=True)
	if action not in allowed:
		frappe.throw(_("This action is not available for the current approval."), frappe.PermissionError)
	reason_field = PAYMENT_REASON_FIELD if doc.doctype == PAYMENT_REQUEST else REASON_FIELD
	apply_workflow({"doctype": doc.doctype, "name": doc.name, reason_field: reason}, action)


def _check_access():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and roles.isdisjoint(STAGE_ROLES.values()):
		raise frappe.PermissionError
	return roles


def _read_doc(doctype, name):
	if not name:
		return None
	try:
		return frappe.get_doc(doctype, name, check_permission="read")
	except (frappe.DoesNotExistError, frappe.PermissionError):
		frappe.clear_last_message()
		return None


def _get_pending(approval, for_update=False):
	roles = _check_access()
	filters = {"name": approval, "status": "Open", "reference_doctype": ["in", DOCTYPES]}
	action = frappe.db.get_value(
		ACTION_DOCTYPE,
		filters,
		["name", "reference_doctype", "reference_name", "workflow_state"],
		as_dict=True,
	)
	if not action:
		frappe.throw(_("This approval is no longer pending. Refresh the list."))
	doc = frappe.get_doc(action.reference_doctype, action.reference_name, for_update=for_update)
	doc.check_permission("read")
	# A returned and resubmitted document can have the same state and a different approval event.
	latest = frappe.db.get_value(
		ACTION_DOCTYPE,
		{
			"reference_doctype": doc.doctype,
			"reference_name": doc.name,
			"workflow_state": doc.workflow_state,
			"status": "Open",
		},
		"name",
		order_by="creation desc, name desc",
		for_update=for_update,
	)
	if action.name != latest or action.workflow_state != doc.workflow_state:
		frappe.throw(_("This approval is no longer pending. Refresh the list."))
	allowed = _decisions(doc, roles)
	if not allowed:
		raise frappe.PermissionError
	return action, doc, allowed


def _decisions(doc, roles):
	user = frappe.session.user
	role = STAGE_ROLES.get(doc.workflow_state)
	if doc.docstatus != 0 or not role or user != "Administrator" and role not in roles:
		return []
	if doc.workflow_state == FINAL_APPROVAL_STATE and not _needs_final_decision(doc, user):
		return []
	return [
		transition.action
		for transition in get_transitions(doc)
		if transition.action in DECISIONS and has_approval_access(user, doc, transition)
	]


def _needs_final_decision(doc, user):
	if user == "Administrator":
		return True
	if doc.doctype == PAYMENT_REQUEST:
		if not payment_request_approval.uses_invoice_route(doc):
			return True
		approvers = payment_request_approval.approvers(doc)
		return (
			(not approvers or user in approvers)
			and user not in payment_request_approval.votes(doc)
			and not has_administrator_approval(doc, payment_request_approval.VOTES)
		)
	return (
		user in get_document_final_approvers(doc)
		and user not in get_document_approved_users(doc)
		and not has_administrator_approval(doc)
	)


def _card(doc, approval, unseen, allowed):
	doc.apply_fieldlevel_read_permissions()
	initiator = doc.owner
	buyer = None
	justification = doc.get(JUSTIFICATION_FIELD)
	source = doc
	if doc.doctype == CPO:
		initiator = doc.get("request_initiator_user") or initiator
		buyer = doc.get("initiator_user")
	elif doc.doctype == PAYMENT_REQUEST:
		initiator = doc.get("custom_initiator_user") or initiator
		source = _payment_source(doc)
		order = source and _read_doc(CPO, source.get("custom_consolidated_purchase_order"))
		if order:
			order.apply_fieldlevel_read_permissions()
			buyer = order.get("initiator_user")
	else:
		justification = doc.get("notes")
	return {
		"approval": approval,
		"doctype": doc.doctype,
		"name": doc.name,
		"creation": doc.creation,
		"initiator": _full_name(initiator),
		"buyer": _full_name(buyer),
		"justification": justification,
		"total": doc.get("grand_total"),
		"currency": doc.get("currency"),
		"unseen": unseen,
		"actions": allowed,
		"preview": _items(source, PREVIEW_LIMIT),
	}


def _full_name(user):
	return (frappe.get_cached_value("User", user, "full_name") or user) if user else None


def _payment_source(doc):
	if doc.get("reference_doctype") not in ("Purchase Invoice", "Purchase Order"):
		return None
	source = _read_doc(doc.reference_doctype, doc.get("reference_name"))
	if source:
		source.apply_fieldlevel_read_permissions()
	return source


def _items(source, limit=None):
	if not source:
		return {"rows": [], "row_count": 0}
	rows = source.get("items") or []
	return {
		"currency": source.get("currency"),
		"row_count": len(rows),
		"rows": [
			{
				"item": row.get("item_name") or row.get("item_code"),
				"supplier": _supplier_name(
					row.get("supplier") if source.doctype == CPO else source.get("supplier")
				),
				"qty": row.get("qty"),
				"uom": row.get("uom"),
				"rate": row.get("rate"),
				"amount": row.get("amount"),
			}
			for row in rows[:limit]
		],
	}


def _supplier_name(name):
	return (frappe.get_cached_value("Supplier", name, "supplier_name") or name) if name else None
