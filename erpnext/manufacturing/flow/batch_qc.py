from functools import reduce

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow.engine import atomic
from erpnext.manufacturing.flow.returns import check_return_role

NEEDS = "Needs Inspection"
PASSED = "Passed"
FAILED = "Failed"
FIELDS = [
	"name",
	"item",
	"qc_status",
	"returned_from_reject",
	"rejected_from",
	"reference_doctype",
	"reference_name",
]


def controlled(item_code):
	return bool(frappe.db.exists("Batch", {"item": item_code, "qc_status": ("is", "set")}))


def batch(batch_no):
	found = frappe.db.get_value("Batch", batch_no, FIELDS, as_dict=True)
	if not found:
		frappe.throw(_("Batch {0} not found").format(batch_no))
	return found


def warehouses(found):
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	rows = get_batch_qty(found.name, item_code=found.item) or []
	held = reduce(
		lambda total, row: {**total, row.warehouse: total.get(row.warehouse, 0) + flt(row.qty)}, rows, {}
	)
	return {warehouse: qty for warehouse, qty in held.items() if qty > 0}


def warehouse_of(found):
	held = warehouses(found)
	if len(held) != 1:
		frappe.throw(
			_("Batch {0} is in {1} warehouses, expected one").format(found.name, len(held))
			if held
			else _("Batch {0} is not on stock").format(found.name)
		)
	return next(iter(held))


def move(found, source, target, remarks):
	qty = warehouses(found).get(source, 0)
	if qty <= 0:
		frappe.throw(_("Batch {0} is not in {1}").format(found.name, source))
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Transfer",
			"purpose": "Material Transfer",
			"company": frappe.db.get_value("Warehouse", source, "company"),
			"remarks": remarks,
			"items": [
				{
					"item_code": found.item,
					"qty": qty,
					"batch_no": found.name,
					"use_serial_batch_fields": 1,
					"s_warehouse": source,
					"t_warehouse": target,
				}
			],
		}
	)
	entry.flags.ignore_permissions = True
	entry.insert()
	entry.submit()
	return entry.name


def check_usable(component):
	batch_no = component.get("batch_no")
	if not batch_no or not controlled(component["item_code"]):
		return {}
	found = batch(batch_no)
	if found.qc_status == FAILED and not found.returned_from_reject:
		frappe.throw(_("Batch {0} failed incoming inspection").format(batch_no))
	if found.qc_status not in (PASSED, FAILED):
		frappe.throw(_("Batch {0} has not passed incoming inspection").format(batch_no))
	return {"from_rejected": component.get("from_rejected") or found.returned_from_reject}


def check_inspectable(batch_no):
	found = batch(batch_no)
	if found.qc_status not in (NEEDS, None, ""):
		frappe.throw(
			_("Batch {0} is already inspected: {1}").format(batch_no, _(found.qc_status, context="Batch"))
		)
	if (
		found.reference_doctype == "Purchase Receipt"
		and frappe.db.get_value("Purchase Receipt", found.reference_name, "docstatus") != 1
	):
		frappe.throw(_("Batch {0} is not on stock yet: submit its Purchase Receipt first").format(batch_no))
	return found


def set_result(batch_no, passed):
	frappe.db.set_value("Batch", batch_no, "qc_status", PASSED if passed else FAILED)


def reject(batch_no, target):
	found = batch(batch_no)
	source = warehouse_of(found)
	if source == target:
		return None
	move(found, source, target, _("Batch {0} failed incoming inspection").format(batch_no))
	frappe.db.set_value("Batch", batch_no, "rejected_from", source)
	return _("Moved to {0}").format(target)


@frappe.whitelist()
@atomic
def return_from_reject(batch_no: str, reason: str):
	check_return_role()
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for returning the batch from reject"))
	found = batch(batch_no)
	if found.qc_status != FAILED or found.returned_from_reject:
		frappe.throw(_("Batch {0} is not rejected").format(batch_no))
	if found.rejected_from:
		move(
			found,
			warehouse_of(found),
			found.rejected_from,
			_("Batch {0} returned from reject").format(batch_no),
		)
	frappe.db.set_value("Batch", batch_no, {"returned_from_reject": 1, "return_reason": reason.strip()})
	frappe.get_doc("Batch", batch_no).add_comment(
		"Info", _("Returned from reject by {0}: {1}").format(frappe.session.user, reason.strip())
	)
	return batch_no
