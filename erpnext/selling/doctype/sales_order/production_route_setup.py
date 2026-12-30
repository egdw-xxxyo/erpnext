import frappe
from frappe.permissions import setup_custom_perms

from erpnext.selling.doctype.sales_order.production_route import (
	ENGINEER_ROLE,
	HEAD_ROLE,
	INITIATOR_ROLE,
	OPERATIONS_ROLE,
)

ORDER_PERMISSIONS = ("read", "write", "create", "submit")


def setup():
	for role in (INITIATOR_ROLE, OPERATIONS_ROLE, HEAD_ROLE, ENGINEER_ROLE):
		if not frappe.db.exists("Role", role):
			frappe.new_doc("Role", role_name=role, desk_access=1, is_custom=1).insert(ignore_permissions=True)
		ensure_permission("Sales Order", role, ("read",))
	ensure_permission("Sales Order", INITIATOR_ROLE, ORDER_PERMISSIONS, if_owner=1)
	ensure_permission("BpAK", INITIATOR_ROLE, ("read",))
	ensure_permission("BpAK", INITIATOR_ROLE, ORDER_PERMISSIONS, if_owner=1)
	ensure_permission("BpAK Template", INITIATOR_ROLE, ("read",))
	for doctype in ("Work Order", "Material Request"):
		ensure_permission(doctype, ENGINEER_ROLE, ("read",))
		ensure_permission(doctype, ENGINEER_ROLE, ORDER_PERMISSIONS, if_owner=1)

	for doctype in ("Company", "Item", "Warehouse", "UOM", "Cost Center", "Project"):
		for role in (INITIATOR_ROLE, ENGINEER_ROLE):
			ensure_permission(doctype, role, ("read",))
	for doctype in (
		"Customer",
		"Address",
		"Contact",
		"Price List",
		"Currency",
		"Territory",
		"Customer Group",
	):
		ensure_permission(doctype, INITIATOR_ROLE, ("read",))
	for doctype in ("BOM", "Operation", "Workstation", "Price List", "Currency"):
		ensure_permission(doctype, ENGINEER_ROLE, ("read",))
	ensure_permission("Account", INITIATOR_ROLE, ("select",))
	ensure_permission("Item Attribute", INITIATOR_ROLE, ("select",))


def ensure_permission(doctype, role, permissions, if_owner=0):
	key = {"parent": doctype, "role": role, "permlevel": 0, "if_owner": if_owner}
	if frappe.db.exists("Custom DocPerm", key):
		return
	setup_custom_perms(doctype)
	frappe.new_doc(
		"Custom DocPerm",
		**key,
		parentfield="permissions",
		parenttype="DocType",
		**dict.fromkeys(permissions, 1),
	).insert(ignore_permissions=True)
	frappe.clear_cache(doctype=doctype)
