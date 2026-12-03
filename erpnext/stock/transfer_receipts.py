import frappe
from frappe.utils import add_days, cstr, flt, nowdate

from erpnext.stock.stock_ledger import make_sl_entries

TRANSFER_PURPOSES = ("Material Transfer", "Material Transfer for Manufacture")


def ensure_receipt_posted(doc, method=None):
	"""`doc_events` on_submit hook: a transfer whose receipt bundle exists must also have its receipt SLE."""
	if doc.purpose not in TRANSFER_PURPOSES:
		return
	_post_missing(doc)


def repair_recent():
	"""Scheduler tick: whatever the cause, a transfer of the last days never stays without its receipt."""
	repair_all(since=add_days(nowdate(), -2))


def repair_all(since=None):
	repaired = []
	for name in _entries_with_inward_bundle(since):
		doc = frappe.get_doc("Stock Entry", name)
		if _post_missing(doc):
			repaired.append(name)
			frappe.db.commit()
	return repaired


def _post_missing(doc):
	sl_entries = []
	for row in doc.items:
		if not cstr(row.t_warehouse) or not cstr(row.s_warehouse):
			continue
		bundle = _receipt_bundle(doc.name, row.name)
		if not bundle or _receipt_posted(doc.name, row.name):
			continue
		sl_entries.append(
			doc.get_sl_entries(
				row,
				{
					"warehouse": cstr(row.t_warehouse),
					"actual_qty": flt(row.transfer_qty),
					"incoming_rate": flt(row.valuation_rate),
					"serial_and_batch_bundle": bundle,
					"recalculate_rate": 1,
				},
			)
		)
	if sl_entries:
		make_sl_entries(sl_entries, allow_negative_stock=True)
	return bool(sl_entries)


def _entries_with_inward_bundle(since=None):
	bundle = frappe.qb.DocType("Serial and Batch Bundle")
	entry = frappe.qb.DocType("Stock Entry")
	query = (
		frappe.qb.from_(bundle)
		.join(entry)
		.on(entry.name == bundle.voucher_no)
		.select(bundle.voucher_no)
		.distinct()
		.where(
			(bundle.voucher_type == "Stock Entry")
			& (bundle.type_of_transaction == "Inward")
			& (bundle.docstatus == 1)
			& (bundle.is_cancelled == 0)
			& (entry.docstatus == 1)
			& (entry.purpose.isin(TRANSFER_PURPOSES))
		)
	)
	if since:
		query = query.where(entry.posting_date >= since)
	rows = query.run()
	return [name for (name,) in rows]


def _receipt_bundle(voucher_no, voucher_detail_no):
	return frappe.db.get_value(
		"Serial and Batch Bundle",
		{
			"voucher_type": "Stock Entry",
			"voucher_no": voucher_no,
			"voucher_detail_no": voucher_detail_no,
			"type_of_transaction": "Inward",
			"docstatus": 1,
			"is_cancelled": 0,
		},
		"name",
	)


def _receipt_posted(voucher_no, voucher_detail_no):
	return frappe.db.exists(
		"Stock Ledger Entry",
		{
			"voucher_type": "Stock Entry",
			"voucher_no": voucher_no,
			"voucher_detail_no": voucher_detail_no,
			"actual_qty": [">", 0],
			"is_cancelled": 0,
		},
	)
