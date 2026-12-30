import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.desk.form.assign_to import _add as add_assignment
from frappe.translate import get_user_lang
from frappe.utils import escape_html, flt, get_datetime, now_datetime, strip_html

from erpnext.selling.doctype.sales_order.fulfillment import settled_orders

ORDER = "Sales Order"
INITIATOR_ROLE = "Sales Order Route Initiator"
OPERATIONS_ROLE = "Sales Order Operations Reviewer"
HEAD_ROLE = "Sales Order Department Head"
ENGINEER_ROLE = "Sales Order Production Engineer"

SUBMITTED = "Awaiting Review Request"
OPERATIONS = "Operational Review"
REWORK = "Operational Review Rework"
REJECTED = "Operational Review Rejected"
REVIEW = "Department Review"
PRODUCTION = "In Production"
READY = "Ready for Packing and Invoicing"
COMPLETE = "Fulfilment Complete"
OPERATIONS_HOLD = (OPERATIONS, REWORK, REJECTED)


def validate_settings(settings):
	companies = set()
	for row in settings.sales_order_production_routes:
		if row.company in companies:
			frappe.throw(_("Configure only one Sales Order production route per company."))
		companies.add(row.company)
		if row.operations_reviewer:
			validate_assignee(row.operations_reviewer, OPERATIONS_ROLE)
		validate_assignee(row.department_head, HEAD_ROLE)
		validate_assignee(row.production_engineer, ENGINEER_ROLE)


def validate_assignee(user, role, order=None):
	if (
		not user
		or not frappe.db.exists("User", {"name": user, "enabled": 1, "user_type": "System User"})
		or not has_role(user, role)
	):
		frappe.throw(_("Select an enabled system user with the {0} role.").format(_(role)))
	if order and not frappe.has_permission(ORDER, "read", doc=order, user=user):
		frappe.throw(_("The user {0} needs access to this Sales Order.").format(user))


def has_role(user, role):
	return user == "Administrator" or role in frappe.get_roles(user)


def preserve_state(order, method=None):
	previous = order.get_doc_before_save()
	if method == "before_update_after_submit" and previous and previous.production_route_stage == REJECTED:
		frappe.throw(_("A rejected Sales Order cannot be changed."))
	order.production_route_stage = previous.production_route_stage if previous else None
	order.production_route_details = previous.production_route_details if previous else None


def initialize(order, method=None):
	if order.order_type != "Sales" or order.is_subcontracted:
		return
	settings = frappe.get_cached_doc("Selling Settings")
	for row in settings.sales_order_production_routes:
		if row.company == order.company:
			if not row.operations_reviewer:
				frappe.throw(
					_("Set an Operations Reviewer in Selling Settings for company {0}.").format(row.company)
				)
			validate_assignee(row.operations_reviewer, OPERATIONS_ROLE, order)
			order.production_route_stage = OPERATIONS
			order.production_route_details = frappe.as_json(
				{
					"operations_reviewer": row.operations_reviewer,
					"department_head": row.department_head,
					"production_engineer": row.production_engineer,
					"submitted": {"by": frappe.session.user, "at": now_datetime()},
				}
			)
			break


def assign_initial_review(order, method=None):
	if order.production_route_stage != OPERATIONS:
		return
	state = get_state(order)
	state["todo"] = assign_stage(order, state["operations_reviewer"], OPERATIONS)
	order.db_set("production_route_details", frappe.as_json(state), update_modified=False, notify=False)


def onload(order, method=None):
	if not order.production_route_stage:
		return
	state = get_state(order)
	stage = (
		COMPLETE
		if eligible_for_completion(order) and settled_orders([order.name])
		else order.production_route_stage
	)
	steps = (
		(state.get("operations_approved"), state["operations_reviewer"])
		if state.get("operations_reviewer")
		else (state.get("submitted"), order.owner),
		(state.get("approved"), state.get("department_head")),
		(state.get("completed"), state.get("production_engineer")),
		(None, None),
		(None, None),
	)
	order.set_onload(
		"production_route",
		{
			"stage": stage,
			"operational_review": bool(state.get("operations_reviewer")),
			"feedback": state.get("operations_feedback"),
			"steps": [get_step(event, assignee) for event, assignee in steps],
			"requested": get_step(state.get("requested")),
			"returned": get_step(state.get("returned")),
			"can_advance": can_advance(order, state),
			"can_create": can_start_production_document(order, state),
		},
	)


def eligible_for_completion(order):
	return (
		order.docstatus == 1
		and order.production_route_stage == READY
		and flt(order.per_billed) >= 100
		and flt(order.per_delivered) >= 100
	)


def get_step(event, assignee=None):
	user = event.get("by") if event else assignee
	return {
		"name": (frappe.get_cached_value("User", user, "full_name") or user) if user else None,
		"at": event.get("at") if event else None,
	}


def get_state(order):
	return frappe.parse_json(order.production_route_details or "{}")


def is_active(order):
	return order.docstatus == 1 and order.status not in ("Closed", "On Hold")


def is_actor(user, assigned_user, role):
	return user == "Administrator" or (user == assigned_user and has_role(user, role))


def can_advance(order, state):
	if not is_active(order):
		return False
	user = frappe.session.user
	if order.production_route_stage in (SUBMITTED, REWORK):
		return is_actor(user, order.owner, INITIATOR_ROLE)
	if order.production_route_stage == OPERATIONS:
		return is_actor(user, state.get("operations_reviewer"), OPERATIONS_ROLE)
	if order.production_route_stage == REVIEW:
		return is_actor(user, state.get("department_head"), HEAD_ROLE)
	return can_start_production_document(order, state)


def can_start_production_document(order, state):
	return (
		is_active(order)
		and order.production_route_stage == PRODUCTION
		and is_actor(frappe.session.user, state.get("production_engineer"), ENGINEER_ROLE)
	)


def require_production_access(order):
	if order.production_route_stage:
		order.check_permission("read")
		if not can_start_production_document(order, get_state(order)):
			frappe.throw(
				_("Only the assigned production engineer can create production documents during this stage."),
				frappe.PermissionError,
			)


def reopen_after_item_change(order, previous):
	if not previous or order.docstatus != 1 or order.production_route_stage != READY:
		return

	def quantities(doc):
		return {
			(row.name, row.item_code): (flt(row.qty), flt(row.stock_qty))
			for row in doc.get("items", [])
			if row.item_code
		}

	if quantities(order) == quantities(previous):
		return

	state = get_state(order)
	engineer = state.get("production_engineer")
	validate_assignee(engineer, ENGINEER_ROLE, order)
	close_assignment(order, state)
	if completed := state.pop("completed", None):
		state.setdefault("previous_completions", []).append(completed)
	state["returned"] = {"by": frappe.session.user, "at": now_datetime()}
	state["todo"] = assign_stage(order, engineer, PRODUCTION)
	values = {"production_route_stage": PRODUCTION, "production_route_details": frappe.as_json(state)}
	order.update(values)
	frappe.db.set_value(ORDER, order.name, values, update_modified=False)


@frappe.whitelist(methods=["POST"])
def advance(
	sales_order: str, stage: str, action: str = "approve", reason: str = "", modified: str | None = None
):
	order = frappe.get_doc(ORDER, sales_order, for_update=True, check_permission="read")
	state = get_state(order)
	if order.production_route_stage != stage or (
		modified and get_datetime(order.modified) != get_datetime(modified)
	):
		frappe.throw(_("The production route has changed. Reload the Sales Order and try again."))
	if not can_advance(order, state):
		frappe.throw(_("You cannot advance the production route at this stage."), frappe.PermissionError)
	if action != "approve" and (stage != OPERATIONS or action not in ("rework", "reject")):
		frappe.throw(_("This action is not available for the current approval."), frappe.PermissionError)
	if action in ("rework", "reject") and not reason.strip():
		frappe.throw(_("Enter a comment for the operational review."))

	if stage == OPERATIONS and action == "rework":
		next_stage, event = REWORK, "operations_feedback"
		assignee, role = order.owner, INITIATOR_ROLE
	elif stage == OPERATIONS and action == "reject":
		next_stage, event = REJECTED, "operations_feedback"
		assignee, role = None, None
	elif stage == REWORK:
		next_stage, event = OPERATIONS, "operations_resubmitted"
		assignee, role = state["operations_reviewer"], OPERATIONS_ROLE
	elif stage in (SUBMITTED, OPERATIONS):
		next_stage, event = REVIEW, "requested"
		assignee, role = state.get("department_head"), HEAD_ROLE
	elif stage == REVIEW:
		next_stage, event = PRODUCTION, "approved"
		assignee, role = state.get("production_engineer"), ENGINEER_ROLE
	else:
		next_stage, event = READY, "completed"
		assignee, role = None, None

	if role:
		validate_assignee(assignee, role, order)
	close_assignment(order, state)
	state[event] = {"by": frappe.session.user, "at": now_datetime()}
	if stage == OPERATIONS and action == "approve":
		state["operations_approved"] = state["requested"]
	elif event == "operations_feedback":
		state[event].update({"reason": reason.strip(), "stage": next_stage})
	if assignee:
		state["todo"] = assign_stage(order, assignee, next_stage)

	frappe.db.set_value(
		ORDER,
		order.name,
		{
			"production_route_stage": next_stage,
			"production_route_details": frappe.as_json(state),
		},
	)
	if event == "operations_feedback":
		order.add_comment("Comment", text=f"{escape_html(_(next_stage))}: {escape_html(reason.strip())}")
		if action == "reject" and frappe.has_permission(ORDER, "read", doc=order, user=order.owner):
			lang = get_user_lang(order.owner)
			enqueue_create_notification(
				[order.owner],
				{
					"type": "Alert",
					"document_type": ORDER,
					"document_name": order.name,
					"from_user": frappe.session.user,
					"title": escape_html(_(REJECTED, lang=lang)),
					"description": escape_html(reason.strip()),
				},
			)


def validate_operational_release(doc, method=None):
	if doc.get("is_return"):
		return
	link = {"Sales Invoice": "sales_order", "Delivery Note": "against_sales_order"}[doc.doctype]
	orders = {row.get(link) for row in doc.items if row.get(link)}
	if orders and frappe.db.exists(
		ORDER, {"name": ["in", list(orders)], "production_route_stage": ["in", OPERATIONS_HOLD]}
	):
		frappe.throw(_("The Sales Order must pass operational review before invoicing or delivery."))


def assign_stage(order, user, stage):
	filters = {"reference_type": ORDER, "reference_name": order.name, "allocated_to": user, "status": "Open"}
	if frappe.db.exists("ToDo", filters):
		return None
	add_assignment(
		{
			"doctype": ORDER,
			"name": order.name,
			"assign_to": [user],
			"description": strip_html(_(stage)),
		},
		ignore_permissions=True,
	)
	return frappe.db.get_value("ToDo", filters, "name")


def close_assignment(order, state):
	if todo_name := state.pop("todo", None):
		filters = {"name": todo_name, "reference_type": ORDER, "reference_name": order.name, "status": "Open"}
		if frappe.db.exists("ToDo", filters):
			todo = frappe.get_doc("ToDo", todo_name)
			todo.status = "Closed"
			todo.save(ignore_permissions=True)


def cancel(order, method=None):
	if order.production_route_stage:
		close_assignment(order, get_state(order))


def make_material_request(order):
	require_production_access(order)
	frappe.has_permission("Material Request", "create", throw=True)
	return frappe.new_doc(
		"Material Request",
		company=order.company,
		material_request_type="Purchase",
		production_sales_order=order.name,
	)


def validate_material_request(doc, method=None):
	previous = doc.get_doc_before_save()
	if previous and previous.production_sales_order and doc.has_value_changed("production_sales_order"):
		frappe.throw(_("The originating Sales Order cannot be changed."))
	if doc.production_sales_order:
		order = frappe.get_doc(ORDER, doc.production_sales_order)
		if doc.company != order.company:
			frappe.throw(_("The Material Request and the Sales Order must belong to the same company."))
		if doc.is_new() or doc.has_value_changed("production_sales_order"):
			order.check_permission("read")
			if not order.production_route_stage:
				frappe.throw(_("This Sales Order has no production route."))
			require_production_access(order)


def validate_work_order(doc, method=None):
	if doc.sales_order and (doc.is_new() or doc.has_value_changed("sales_order")):
		order = frappe.get_doc(ORDER, doc.sales_order)
		if order.production_route_stage:
			require_production_access(order)
			if doc.company != order.company:
				frappe.throw(_("The Work Order and the Sales Order must belong to the same company."))
