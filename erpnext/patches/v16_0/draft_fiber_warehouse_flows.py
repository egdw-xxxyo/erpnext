import json
from collections import Counter

import frappe

from erpnext.manufacturing.fo.reels import REEL_INSPECTION_TEMPLATE, THICKNESS_ATTRIBUTE

RECEIVING = "Приймання волокна"
INVENTORY = "Інвентаризація волокна"
INSPECTION = "ОТК бобін"


def _fiber_items():
	return frappe.get_all(
		"Item",
		filters={
			"name": (
				"in",
				frappe.get_all(
					"Item Variant Attribute",
					filters={"parenttype": "Item", "attribute": THICKNESS_ATTRIBUTE},
					pluck="parent",
				)
				or [""],
			),
			"has_batch_no": 1,
			"has_variants": 0,
			"disabled": 0,
		},
		pluck="name",
	)


def _company(items):
	found = Counter(
		frappe.get_all("Item Default", filters={"parent": ("in", items or [""])}, pluck="company")
	).most_common(1)
	return (found and found[0][0]) or frappe.defaults.get_global_default("company")


def _fiber_warehouse(items, company):
	found = Counter(
		warehouse
		for warehouse in frappe.get_all(
			"Item Default",
			filters={"parent": ("in", items or [""]), "company": company},
			pluck="default_warehouse",
		)
		if warehouse
	).most_common(1)
	return found[0][0] if found else None


def _reject_warehouse(company):
	active = frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
	params = frappe.get_all(
		"Process Route Hook",
		filters={"parent": ("in", active or [""]), "action": "reject_batch"},
		pluck="params",
	)
	return next(
		(
			warehouse
			for warehouse in (json.loads(raw or "{}").get("reject_warehouse") for raw in params)
			if warehouse and frappe.db.get_value("Warehouse", warehouse, "company") == company
		),
		None,
	)


def _reason(name):
	return name if frappe.db.exists("Disposal Reason", name) else None


def _draft(name, items, **fields):
	if frappe.db.exists("Warehouse Flow", name):
		return
	frappe.get_doc(
		{
			"doctype": "Warehouse Flow",
			"flow_name": name,
			"enabled": 0,
			"items": [{"item_code": item} for item in items],
			**fields,
		}
	).insert(ignore_permissions=True, ignore_mandatory=True)


def execute():
	for doctype in ("warehouse_flow_item", "warehouse_flow", "warehouse_count_item", "warehouse_count"):
		frappe.reload_doc("stock", "doctype", doctype)
	items = _fiber_items()
	if not items:
		return
	company = _company(items)
	fiber = _fiber_warehouse(items, company)
	reject = _reject_warehouse(company)
	template = (
		REEL_INSPECTION_TEMPLATE
		if frappe.db.exists("Quality Inspection Template", REEL_INSPECTION_TEMPLATE)
		else None
	)
	common = {"company": company, "reject_warehouse": reject}
	_draft(
		RECEIVING,
		items,
		**common,
		piece_mode="New Batch per Piece",
		qty_source="Enter on Each Line",
		batch_prefix="REEL-",
		needs_qc=1,
		print_label=1,
		target_warehouse=fiber,
		allow_purchase_receipt=1,
	)
	_draft(
		INVENTORY,
		items,
		**common,
		piece_mode="New Batch per Piece",
		qty_source="Enter on Each Line",
		batch_prefix="REEL-",
		ask_decision=1,
		default_reason=_reason("Довге зберігання"),
		target_warehouse=fiber,
		allow_receipt=1,
	)
	_draft(
		INSPECTION,
		items,
		**common,
		piece_mode="Existing Stock",
		qty_source="One per Scan",
		inspection_template=template,
		source_warehouse=fiber,
		target_warehouse=fiber,
		allow_transfer=1,
	)
