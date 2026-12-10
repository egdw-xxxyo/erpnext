import frappe
from frappe.utils.nestedset import rebuild_tree


def execute():
	"""Hand-made classifier nodes were saved without maintaining lft/rgt; rebuild them."""
	if frappe.db.table_exists("ESKD Classifier"):
		rebuild_tree("ESKD Classifier")
