from collections import defaultdict

import frappe
from frappe import _

from erpnext.selling.doctype.sales_order.order_setup import enabled_users

GROUP = "Sales Order Update Group"
RECIPIENT = "Sales Order Update Recipient"


def group_users(groups):
	members = defaultdict(list)
	if groups:
		for row in frappe.get_all(
			RECIPIENT,
			filters={"parenttype": GROUP, "parentfield": "members", "parent": ["in", groups]},
			fields=["parent", "user"],
			order_by="idx asc",
		):
			if row.user:
				members[row.parent].append(row.user)
	return members


def selected_groups(order):
	return [row.group for row in order.get("update_recipient_groups", []) if row.group]


def default_groups():
	return frappe.get_all(GROUP, filters={"select_by_default": 1}, pluck="name", order_by="group_name asc")


def validate_groups(order):
	groups = selected_groups(order)
	if len(groups) != len(set(groups)):
		frappe.throw(_("Each update group can only be selected once."))


def notification_users(order):
	users = {row.user for row in order.get("update_recipients", []) if row.user}
	for members in group_users(selected_groups(order)).values():
		users.update(members)
	return enabled_users(users)


def get_groups(names=None, *, active_users_only=True):
	if names == []:
		return []
	groups = frappe.get_all(
		GROUP,
		filters={"name": ["in", names]} if names is not None else {},
		fields=["name", "group_name", "select_by_default"],
		order_by="group_name asc",
	)
	users = group_users([group.name for group in groups])
	active = None
	if active_users_only:
		active = enabled_users({user for members in users.values() for user in members})
	for group in groups:
		group.members = [user for user in users[group.name] if active is None or user in active]
	return groups


@frappe.whitelist(methods=["GET"])
def get_settings_groups():
	frappe.has_permission("Selling Settings", "read", throw=True)
	groups = get_groups(active_users_only=False)
	members = {user for group in groups for user in group.members}
	names = {}
	if members:
		names = dict(
			frappe.get_all(
				"User",
				filters={"name": ["in", list(members)]},
				fields=["name", "full_name"],
				as_list=True,
			)
		)
	for group in groups:
		group.member_names = [names.get(user) or user for user in group.members]
	return groups


@frappe.whitelist(methods=["GET"])
def get_order_groups(sales_order: str | None = None):
	if not sales_order:
		frappe.has_permission("Sales Order", "create", throw=True)
		return get_groups()

	order = frappe.get_doc("Sales Order", sales_order, check_permission="read")
	if not order.docstatus.is_draft() or not order.has_permission("write"):
		return get_groups(selected_groups(order))
	return get_groups()
