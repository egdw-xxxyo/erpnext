import re

import frappe
from frappe import _
from frappe.utils import cstr, get_datetime, now_datetime

from erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order import (
	COMPLETED_PROCUREMENT_STATUS,
)
from erpnext.buying.procurement_workflow import (
	BUYER_ROLE,
	DEPARTMENT_HEAD_ROLE,
	FINAL_APPROVER_ROLE,
	MATERIAL_REQUEST_INITIATOR_ROLE,
	MATERIAL_REQUEST_PREPARER_ROLE,
	PAYMENT_INITIATOR_ROLE,
	TREASURER_ROLE,
)

CPO = "Consolidated Purchase Order"
SHIPMENT_FIELDS = ("supplier", "delivery_type", "tracking_number", "recipient_name", "recipient_phone")
SHIPMENT_ADD_ROLES = {
	MATERIAL_REQUEST_INITIATOR_ROLE,
	MATERIAL_REQUEST_PREPARER_ROLE,
	BUYER_ROLE,
	PAYMENT_INITIATOR_ROLE,
	DEPARTMENT_HEAD_ROLE,
	FINAL_APPROVER_ROLE,
	TREASURER_ROLE,
}
SHIPMENT_REMOVE_ROLES = {BUYER_ROLE, TREASURER_ROLE}
S10 = r"[A-Z]{2}[0-9]{9}[A-Z]{2}"
DELIVERY_METHODS = {
	"Nova Poshta": {
		"pattern": r"[0-9]{14}",
		"max_length": 14,
		"hint": "14 digits",
		"example": "20450123456789",
		"numeric": True,
	},
	"Ukrposhta": {
		"pattern": rf"[0-9]{{13}}|{S10}",
		"max_length": 13,
		"hint": "13 digits or an international postal number (S10)",
		"example": "0100100002498",
	},
	"International Mail (S10)": {
		"pattern": S10,
		"max_length": 13,
		"hint": "2 Latin letters, 9 digits and 2 Latin letters",
		"example": "RR123456785UA",
	},
	"Meest": {
		"pattern": r"(?=[A-Z0-9]*[0-9])[A-Z0-9]{6,32}",
		"max_length": 32,
		"hint": "6–32 Latin letters or digits, including at least one digit",
		"example": "CV123456785UA",
	},
	"Other Postal Carrier": {
		"pattern": r"(?=[A-Z0-9]*[0-9])[A-Z0-9]{4,40}",
		"max_length": 40,
		"hint": "4–40 Latin letters or digits, including at least one digit",
	},
	"Courier": {},
	"Self Pickup": {},
	"Other": {},
}


@frappe.whitelist()
def get_delivery_methods():
	return DELIVERY_METHODS


def can_add_shipment(doc):
	return _can_change_shipments(doc, SHIPMENT_ADD_ROLES)


def can_remove_shipment(doc):
	return _can_change_shipments(doc, SHIPMENT_REMOVE_ROLES)


def _can_change_shipments(doc, roles):
	return doc.procurement_completion_status != COMPLETED_PROCUREMENT_STATUS and (
		frappe.has_permission(doc=doc, ptype="write") or bool(roles.intersection(frappe.get_roles()))
	)


def normalize_waybill(value):
	return re.sub(r"[\s-]+", "", cstr(value)).upper()


def recipient_phone_key(value):
	compact = re.sub(r"[\s().-]", "", cstr(value))
	match = re.fullmatch(r"(?:\+?38|0038)?(0[0-9]{9})", compact)
	return match[1] if match else None


def normalize_recipient_phone(value):
	if not cstr(value).strip():
		return None
	phone = recipient_phone_key(value)
	if not phone:
		frappe.throw(_("Enter the recipient phone in the format +38 (0XX) XXX-XX-XX."))
	return f"+38 ({phone[:3]}) {phone[3:6]}-{phone[6:8]}-{phone[8:]}"


def validate_waybill(delivery_type, tracking_number):
	method = DELIVERY_METHODS.get(delivery_type)
	if method is None:
		frappe.throw(_("Select a delivery method."))
	if not method:
		return None
	tracking_number = normalize_waybill(tracking_number)
	if not tracking_number:
		frappe.throw(_("Enter the delivery waybill number."))
	if not re.fullmatch(method["pattern"], tracking_number):
		frappe.throw(
			_("Invalid waybill number for {0}. Expected format: {1}.").format(
				_(delivery_type), _(method["hint"])
			)
		)
	return tracking_number


def _validate_shipment(doc, shipment):
	shipment.tracking_number = validate_waybill(shipment.delivery_type, shipment.tracking_number)
	if shipment.supplier and not any(item.supplier == shipment.supplier for item in doc.items):
		frappe.throw(_("Select a supplier from this consolidated order."))
	shipment.recipient_name = cstr(shipment.recipient_name).strip() or None
	shipment.recipient_phone = normalize_recipient_phone(shipment.recipient_phone)


def validate_shipments(doc):
	before = doc.get_doc_before_save()
	if before:

		def values(order):
			return [
				(row.name, *(row.get(field) for field in SHIPMENT_FIELDS))
				for row in order.get("shipments", [])
			]

		if values(doc) != values(before):
			frappe.throw(_("Use the Delivery tab to manage shipments on a saved order."))
		return
	for shipment in doc.get("shipments", []):
		_validate_shipment(doc, shipment)


def _get_order_for_shipment_change(name, modified, has_operation_permission):
	doc = frappe.get_doc(CPO, name, for_update=True)
	doc.check_permission("read")
	if doc.procurement_completion_status == COMPLETED_PROCUREMENT_STATUS:
		frappe.throw(_("Deliveries can no longer be changed after procurement is completed."))
	if not has_operation_permission(doc):
		frappe.throw(_("Not permitted to manage deliveries on this order."), frappe.PermissionError)
	if get_datetime(modified) != get_datetime(doc.modified):
		frappe.throw(_("Please refresh to get the latest document."), frappe.TimestampMismatchError)
	return doc


def _update_order_revision(name):
	# Invalidate stale parent copies so ordinary saves cannot revert delivery changes.
	revision = {"modified": now_datetime(), "modified_by": frappe.session.user}
	frappe.db.set_value(CPO, name, revision, update_modified=False)
	return revision


@frappe.whitelist(methods=["POST"])
def add_shipment(
	name: str,
	modified: str,
	delivery_type: str,
	supplier: str | None = None,
	tracking_number: str | None = None,
	recipient_name: str | None = None,
	recipient_phone: str | None = None,
):
	doc = _get_order_for_shipment_change(name, modified, can_add_shipment)
	shipment = doc.append(
		"shipments",
		{
			"supplier": supplier or None,
			"delivery_type": delivery_type,
			"tracking_number": tracking_number,
			"recipient_name": recipient_name,
			"recipient_phone": recipient_phone,
		},
	)
	_validate_shipment(doc, shipment)
	# Append without saving the procurement document or triggering its workflow.
	shipment.insert(ignore_permissions=True)
	return {"shipment": shipment.as_dict(), **_update_order_revision(name)}


@frappe.whitelist(methods=["POST"])
def remove_shipment(name: str, modified: str, shipment_name: str):
	doc = _get_order_for_shipment_change(name, modified, can_remove_shipment)
	shipment = next((row for row in doc.shipments if row.name == shipment_name), None)
	if shipment is None:
		frappe.throw(_("Delivery not found on this order."), frappe.DoesNotExistError)
	doc.remove(shipment)
	# Update only the child table, including when the parent has been submitted.
	doc.update_child_table("shipments")
	return _update_order_revision(name)
