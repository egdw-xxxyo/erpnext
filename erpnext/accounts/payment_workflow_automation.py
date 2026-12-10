import frappe
from frappe import _

from erpnext.buying.procurement_assignment import _add as add_assignment

PAYMENT_REQUEST_DOCTYPE = "Payment Request"
ALL_ASSIGNMENT_DAYS = (
	"Monday",
	"Tuesday",
	"Wednesday",
	"Thursday",
	"Friday",
	"Saturday",
	"Sunday",
)

NOTIFICATION_NAME = "Payments: сповіщення про етап погодження"


def _get_assignment_rules():
	"""Build site-aware assignment specs without keeping translated values in module state."""
	return (
		{
			"name": "Payments: завдання ініціатору",
			"priority": 40,
			"condition": "workflow_state in ('Чернетка', 'Потребує доопрацювання')",
			"unassign_condition": "workflow_state not in ('Чернетка', 'Потребує доопрацювання')",
			"rule": "Based on Field",
			"field": "custom_initiator_user",
			"description": _("Process Payment Request {{ name }} at stage “{{ workflow_state }}”."),
		},
		{
			"name": "Payments: завдання керівнику підрозділу",
			"priority": 30,
			"condition": "workflow_state == 'Перевірка підрозділу'",
			"unassign_condition": "workflow_state != 'Перевірка підрозділу'",
			"user": "payments.department.head@example.invalid",
			"description": _("Review Payment Request {{ name }} from the department."),
		},
		{
			"name": "Payments: завдання фінальному погоджувачу",
			"priority": 20,
			"condition": "workflow_state == 'Фінальне погодження'",
			"unassign_condition": "workflow_state != 'Фінальне погодження'",
			"user": "payments.final.approver@example.invalid",
			"description": _("Perform the final approval of Payment Request {{ name }}."),
		},
		{
			"name": "Payments: завдання казначею",
			"priority": 10,
			"condition": "workflow_state == 'Перевірка казначейства'",
			"unassign_condition": "workflow_state != 'Перевірка казначейства'",
			"user": "payments.treasury@example.invalid",
			"description": _("Review and schedule payment for Payment Request {{ name }}."),
		},
	)


def _get_demo_notification_users():
	return tuple(
		sorted(
			{rule["user"] for rule in _get_assignment_rules() if rule.get("user")}
			| {"payments.auditor@example.invalid"}
		)
	)


def sync_automation_configuration():
	"""Synchronize production-safe automation with an Administrator fallback."""
	for rule in _get_assignment_rules():
		_ensure_assignment_rule(rule, default_user="Administrator")
	_ensure_notification()
	frappe.clear_cache(doctype=PAYMENT_REQUEST_DOCTYPE)


def sync_demo_automation_configuration():
	"""Create local demo assignments after the demo users have been seeded."""
	for rule in _get_assignment_rules():
		_ensure_assignment_rule(rule, default_user=rule.get("user") or "Administrator")
	_ensure_notification()
	_ensure_demo_notification_settings()
	frappe.clear_cache(doctype=PAYMENT_REQUEST_DOCTYPE)


def apply_rules_to_existing_requests():
	"""Synchronize quiet stage assignments on requests created before setup."""
	requests = frappe.get_all(
		PAYMENT_REQUEST_DOCTYPE,
		filters={"docstatus": ["<", 2]},
		pluck="name",
	)
	for name in requests:
		sync_payment_request_assignment(frappe.get_doc(PAYMENT_REQUEST_DOCTYPE, name))
	# This patch helper is called explicitly outside the request transaction.
	frappe.db.commit()  # nosemgrep: frappe-semgrep-rules.rules.frappe-manual-commit
	return requests


def _ensure_assignment_rule(spec, default_user="Administrator"):
	is_new = not frappe.db.exists("Assignment Rule", spec["name"])
	if not is_new:
		doc = frappe.get_doc("Assignment Rule", spec["name"])
	else:
		doc = frappe.new_doc("Assignment Rule")
		doc.name = spec["name"]

	changed = is_new
	values = {
		"document_type": PAYMENT_REQUEST_DOCTYPE,
		"priority": spec["priority"],
		# We keep Assignment Rules as Desk-managed routing configuration, but apply them
		# ourselves so leaving a stage closes its ToDo without a misleading cancellation alert.
		"disabled": 1,
		"description": spec["description"],
		"assign_condition": spec["condition"],
		"unassign_condition": spec["unassign_condition"],
		"close_condition": "workflow_state in ('Погоджено', 'Відхилено')",
		"rule": spec.get("rule", "Round Robin"),
		"field": spec.get("field"),
		"due_date_based_on": "custom_requested_payment_date",
	}
	for fieldname, value in values.items():
		if doc.get(fieldname) != value:
			doc.set(fieldname, value)
			changed = True
	# Users configured in Desk are production data. Seed a valid fallback only on
	# first creation and never replace administrators' later choices on deploy.
	if is_new:
		doc.set("users", [{"user": default_user}] if spec.get("user") else [])
	if [row.day for row in doc.get("assignment_days") or []] != list(ALL_ASSIGNMENT_DAYS):
		doc.set("assignment_days", [{"day": day} for day in ALL_ASSIGNMENT_DAYS])
		changed = True
	if changed:
		_save(doc)


def _ensure_notification():
	is_new = not frappe.db.exists("Notification", NOTIFICATION_NAME)
	if not is_new:
		doc = frappe.get_doc("Notification", NOTIFICATION_NAME)
	else:
		doc = frappe.new_doc("Notification")
		doc.name = NOTIFICATION_NAME

	# A newly created assignment already produces the useful System Notification.
	# The former stage-change notification duplicated it for every assignee.
	changed = is_new
	values = {
		"enabled": 0,
		"channel": "System Notification",
		"document_type": PAYMENT_REQUEST_DOCTYPE,
		"event": "Value Change",
		"value_changed": "workflow_state",
		"condition": (
			"doc.workflow_state in ('Перевірка підрозділу', 'Фінальне погодження', "
			"'Перевірка казначейства', 'Потребує доопрацювання')"
		),
		"send_to_all_assignees": 1,
		"subject": _("Request {{ doc.name }}: {{ doc.workflow_state }}"),
		"message": _("Payment Request <b>{{ doc.name }}</b> moved to stage <b>{{ doc.workflow_state }}</b>."),
	}
	for fieldname, value in values.items():
		if doc.get(fieldname) != value:
			doc.set(fieldname, value)
			changed = True
	if doc.get("recipients"):
		doc.set("recipients", [])
		changed = True
	if changed:
		_save(doc)


def sync_payment_request_assignment(doc, method=None):
	"""Assign the active payment stage and quietly close the previous stage's ToDo."""
	if frappe.flags.in_migrate or doc.doctype != PAYMENT_REQUEST_DOCTYPE:
		return

	assignment_rules = _get_assignment_rules()
	matching = next((spec for spec in assignment_rules if _matches_stage(spec, doc)), None)
	managed_rules = [spec["name"] for spec in assignment_rules]
	open_todos = frappe.get_all(
		"ToDo",
		filters={
			"reference_type": PAYMENT_REQUEST_DOCTYPE,
			"reference_name": doc.name,
			"assignment_rule": ["in", managed_rules],
			"status": "Open",
		},
		fields=["name", "assignment_rule", "allocated_to"],
	)

	from erpnext.accounts.payment_request_approval import FINAL, approvers, uses_invoice_route, votes
	from erpnext.buying.procurement_final_approval import has_administrator_approval

	if matching and doc.workflow_state == FINAL and uses_invoice_route(doc) and approvers(doc):
		target_users = (
			[]
			if has_administrator_approval(doc, "custom_payment_ceo_votes")
			else [user for user in approvers(doc) if user not in votes(doc)]
		)
	else:
		user = _get_stage_user(matching, doc) if matching else None
		target_users = [user] if user else []
	for todo in open_todos:
		if matching and todo.assignment_rule == matching["name"] and todo.allocated_to in target_users:
			continue
		todo_doc = frappe.get_doc("ToDo", todo.name)
		todo_doc.status = "Closed"
		todo_doc.save(ignore_permissions=True)

	if not matching:
		return
	for target_user in target_users:
		if not frappe.db.get_value("User", target_user, "enabled") or any(
			todo.assignment_rule == matching["name"] and todo.allocated_to == target_user
			for todo in open_todos
		):
			continue
		_assign_stage_user(matching, doc, target_user)


def _assign_stage_user(matching, doc, target_user):
	rule = frappe.get_doc("Assignment Rule", matching["name"])
	add_assignment(
		{
			"assign_to": [target_user],
			"doctype": PAYMENT_REQUEST_DOCTYPE,
			"name": doc.name,
			# Assignment Rule descriptions are created by this module, not by request input.
			# nosemgrep: frappe-semgrep-rules.rules.security.frappe-ssti
			"description": frappe.render_template(rule.description, doc.as_dict()),
			"assignment_rule": rule.name,
			"date": doc.get(rule.due_date_based_on) if rule.due_date_based_on else None,
		},
		ignore_permissions=True,
	)
	if rule.rule == "Round Robin":
		rule.db_set("last_user", target_user)


def _matches_stage(spec, doc):
	return bool(frappe.safe_eval(spec["condition"], None, doc.as_dict()))


def _get_stage_user(spec, doc):
	if not spec:
		return None
	if spec.get("field"):
		return doc.get(spec["field"])
	rule = frappe.get_doc("Assignment Rule", spec["name"])
	return rule.get_user(doc.as_dict())


def _ensure_demo_notification_settings():
	"""Keep Desk notifications enabled without requiring outgoing email locally."""
	for user in _get_demo_notification_users():
		if frappe.db.exists("Notification Settings", user):
			doc = frappe.get_doc("Notification Settings", user)
		else:
			doc = frappe.new_doc("Notification Settings")
			doc.name = user

		doc.user = user
		doc.enabled = 1
		doc.enable_email_notifications = 0
		_save(doc)


def _save(doc):
	if doc.is_new():
		doc.insert(ignore_permissions=True)
	else:
		doc.save(ignore_permissions=True)
