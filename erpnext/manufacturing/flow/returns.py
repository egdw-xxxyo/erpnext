import frappe
from frappe import _

RETURN_ROLES = ("Stock Manager", "Manufacturing Manager")


def can_return():
	return bool(set(RETURN_ROLES) & set(frappe.get_roles()))


def check_return_role():
	if not can_return():
		frappe.throw(_("Only the warehouse head or the production manager can return from reject"))


def set_onload(doc, method=None):
	doc.set_onload("can_return", can_return())
