import frappe
from frappe import _
from frappe.desk.form.save import savedocs
from frappe.model.create_new import get_new_doc
from frappe.utils import cint, getdate

from erpnext.utilities.regional import temporary_flag


def enabled_users(users):
	if not users:
		return set()
	return set(
		frappe.get_all(
			"User",
			filters={"name": ["in", list(users)], "enabled": 1, "user_type": "System User"},
			pluck="name",
		)
	) - {"Guest"}


def default_recipients():
	settings = frappe.get_cached_doc("Selling Settings")
	users = list(dict.fromkeys(row.user for row in settings.get("sales_order_update_recipients", [])))
	enabled = enabled_users(users)
	return [user for user in users if user in enabled]


@frappe.whitelist()
def get_default_recipients():
	frappe.has_permission("Sales Order", "create", throw=True)
	return default_recipients()


def validate_recipients(doc, fieldname):
	users = [row.user for row in doc.get(fieldname, []) if row.user]
	if not users:
		return
	if len(users) != len(set(users)):
		frappe.throw(_("Each update recipient can only be selected once."))
	previous = doc.get_doc_before_save()
	old_users = {row.user for row in previous.get(fieldname, [])} if previous else set()
	added = set(users) - old_users
	if added - enabled_users(added):
		frappe.throw(_("Select active Desk users as update recipients."))


def _wizard_items(data):
	items = data.get("items") or []
	unfinished = [row for row in items if not row.get("item_code")]
	if not unfinished:
		return items

	# Frappe creates a starter row for required tables in the full form.
	defaults = get_new_doc(
		"Sales Order Item", parent_doc=frappe._dict(data), parentfield="items", as_dict=True
	)
	defaults["delivery_date"] = data.get("delivery_date")
	if data.get("set_warehouse"):
		defaults["warehouse"] = data["set_warehouse"]
	item_fields = frappe.get_meta("Sales Order Item").fields
	for row in unfinished:
		if not row.get("__islocal") or any(
			row.get(field.fieldname) and row[field.fieldname] != defaults.get(field.fieldname)
			for field in item_fields
		):
			frappe.throw(_("Complete unfinished item rows in the full form before continuing."))
	return [row for row in items if row.get("item_code")]


def prepare_draft_items(data):
	data["items"] = _wizard_items(data)
	if not data["items"]:
		for fieldname in ("grand_total", "base_grand_total", "rounded_total", "base_rounded_total"):
			if data.get(fieldname) is None:
				data[fieldname] = 0


@frappe.whitelist(methods=["POST"])
def save_wizard_step(doc: str | dict, next_step: int | str):
	data = frappe.parse_json(doc)
	next_step = cint(next_step)
	if not isinstance(data, dict) or data.get("doctype") != "Sales Order" or cint(data.get("docstatus")):
		frappe.throw(_("The wizard only saves Sales Order drafts."))

	if data.get("__islocal"):
		frappe.has_permission("Sales Order", "create", throw=True)
		current_step = 1
		data = {**get_new_doc("Sales Order", as_dict=True), **data}
	else:
		order = frappe.get_doc("Sales Order", data.get("name"))
		order.check_permission("write")
		if not order.docstatus.is_draft():
			frappe.throw(_("The wizard only saves Sales Order drafts."))
		current_step = cint(order.order_wizard_step) or 1

	if (current_step, next_step) not in {(1, 2), (2, 1), (2, 3), (3, 2), (3, 4), (4, 3)}:
		frappe.throw(_("Reload the order to continue from the saved step."))

	if not data.get("delivery_date"):
		frappe.throw(_("Please enter Delivery Date"))
	if data.get("transaction_date") and getdate(data["delivery_date"]) < getdate(data["transaction_date"]):
		frappe.throw(_("Expected Delivery Date should be after Sales Order Date"))

	prepare_draft_items(data)
	data["order_wizard_step"] = next_step
	with temporary_flag("saving_sales_order_wizard_step", True):
		savedocs(frappe.as_json(data), "Save")
