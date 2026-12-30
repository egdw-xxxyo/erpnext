import frappe
from frappe import _

from erpnext.selling.doctype.sales_order.order_setup import enabled_users
from erpnext.selling.doctype.sales_order.recipient_groups import GROUP


def execute():
	settings = frappe.get_doc("Selling Settings")
	users = list(
		dict.fromkeys(row.user for row in settings.get("sales_order_update_recipients", []) if row.user)
	)
	active = enabled_users(users)
	if not active or frappe.db.exists(GROUP, "legacy-default"):
		return

	language = frappe.db.get_single_value("System Settings", "language")
	frappe.get_doc(
		{
			"doctype": GROUP,
			"group_name": _("Default Sales Order Update Recipients", lang=language),
			"select_by_default": 1,
			"members": [{"user": user} for user in users if user in active],
		}
	).insert(ignore_permissions=True, set_name="legacy-default")
