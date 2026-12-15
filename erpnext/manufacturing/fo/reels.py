import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import add_days, flt, now_datetime, nowdate

from erpnext import get_company_currency
from erpnext.manufacturing.flow import batch_attributes, batch_qc
from erpnext.manufacturing.flow.engine import atomic

LOSS_PARAMETER = "Загасання волокна"
REEL_INSPECTION_TEMPLATE = "Вхідний контроль волокна"
REEL_LOSS_LIMIT = 0.5
THICKNESS_ATTRIBUTE = "Товщина волокна"
MAX_ROWS_AT_ONCE = 100
SUBMIT_SECONDS = 3600
DRAFT_DAYS = 3


def new_reel_number():
	return make_autoname("REEL-.#####", "Batch")


OPEN_ORDER_STATUSES = ("To Receive and Bill", "To Receive")


def _order(purchase_order):
	if not purchase_order:
		return None
	order = frappe.get_doc("Purchase Order", purchase_order)
	if order.docstatus != 1 or order.status not in OPEN_ORDER_STATUSES:
		frappe.throw(_("Purchase Order {0} is not open for receiving").format(purchase_order))
	return order


def _receipt_order(receipt):
	return next((row.purchase_order for row in receipt.items if row.purchase_order), None)


def _assert_same_batch(receipt, supplier, purchase_order):
	if supplier and receipt.supplier != supplier:
		frappe.throw(
			_("Draft {0} is for supplier {1}. Add it to stock first or switch the supplier back").format(
				receipt.name, receipt.supplier
			)
		)
	if _receipt_order(receipt) != (purchase_order or None):
		frappe.throw(
			_("Draft {0} is for {1}. Add it to stock first or switch the order back").format(
				receipt.name, _receipt_order(receipt) or _("direct input")
			)
		)


def _draft_receipt(purchase_receipt, supplier, company, order):
	if purchase_receipt:
		receipt = frappe.get_doc("Purchase Receipt", purchase_receipt)
		if receipt.docstatus != 0:
			frappe.throw(_("Purchase Receipt {0} is already submitted").format(purchase_receipt))
		_assert_same_batch(receipt, supplier, order and order.name)
		return receipt
	if not supplier:
		frappe.throw(_("Choose a supplier"))
	return _new_receipt(supplier, company, order)


def _submitting_key(receipt):
	return f"fo_submitting:{receipt}"


def open_draft(supplier, purchase_order=None):
	return next(
		(
			name
			for name in frappe.get_all(
				"Purchase Receipt",
				filters={
					"docstatus": 0,
					"supplier": supplier,
					"modified": (">", add_days(now_datetime(), -DRAFT_DAYS)),
				},
				pluck="name",
				order_by="creation desc",
			)
			if not frappe.cache.get_value(_submitting_key(name))
			and frappe.db.exists("Batch", {"reference_name": name, "qc_status": batch_qc.NEEDS})
			and _draft_order(name) == (purchase_order or None)
		),
		None,
	)


def _draft_order(receipt):
	return (
		frappe.db.get_value(
			"Purchase Receipt Item", {"parent": receipt, "purchase_order": ("is", "set")}, "purchase_order"
		)
		or None
	)


def _new_receipt(supplier, company, order):
	company = (order and order.company) or company or frappe.defaults.get_user_default("Company")
	return frappe.get_doc(
		{
			"doctype": "Purchase Receipt",
			"supplier": supplier,
			"company": company,
			"currency": order.currency if order else get_company_currency(company),
			"conversion_rate": order.conversion_rate if order else 1,
			"buying_price_list": order and order.buying_price_list,
			"posting_date": nowdate(),
			"status": "Draft",
		}
	)


def fiber_thickness(item_code):
	return frappe.db.get_value(
		"Item Variant Attribute",
		{"parent": item_code, "parenttype": "Item", "attribute": THICKNESS_ATTRIBUTE},
		"attribute_value",
	)


def _check_fiber_item(item_code):
	item = frappe.db.get_value("Item", item_code, ["has_batch_no", "disabled", "has_variants"], as_dict=True)
	if not item or item.disabled or not item.has_batch_no:
		frappe.throw(_("{0} is not a fiber item tracked by reel").format(item_code))
	if item.has_variants:
		frappe.throw(_("{0} is a template: choose a specific fiber item").format(item_code))


def order_fiber_item(purchase_order):
	items = sorted(
		{
			row.item_code
			for row in _order(purchase_order).items
			if frappe.get_cached_value("Item", row.item_code, "has_batch_no")
		}
	)
	if len(items) != 1:
		frappe.throw(_("Choose the fiber item of order {0}").format(purchase_order))
	return items[0]


def _drafted(receipt, row_name):
	return sum(flt(row.received_qty) for row in receipt.items if row.purchase_order_item == row_name)


def _room(row, receipt):
	from erpnext.controllers.status_updater import get_allowance_for

	allowance = flt(get_allowance_for(row.item_code)[0])
	return flt(row.qty) * (1 + allowance / 100) - flt(row.received_qty) - _drafted(receipt, row.name)


def _room_km(row, receipt):
	return flt(_room(row, receipt) * flt(row.conversion_factor or 1), 3)


def _order_row(order, item_code, km, receipt):
	rows = [row for row in order.items if row.item_code == item_code]
	if not rows:
		frappe.throw(_("{0} is not in order {1}").format(item_code, order.name))
	fitting = next((row for row in rows if _room_km(row, receipt) >= flt(km, 3)), None)
	if not fitting:
		left = sum(max(_room_km(row, receipt), 0) for row in rows)
		frappe.throw(
			_("Order {0} has only {1} km of {2} left to receive").format(order.name, flt(left, 3), item_code)
		)
	return fitting


def _default_warehouse(item_code, company):
	warehouse = frappe.db.get_value(
		"Item Default", {"parent": item_code, "company": company}, "default_warehouse"
	) or frappe.db.get_single_value("Stock Settings", "default_warehouse")
	if not warehouse:
		frappe.throw(
			_("Set the default warehouse of {0} or receive it by a purchase order").format(item_code)
		)
	return warehouse


def _card_rate(item_code):
	rate = flt(frappe.db.get_value("Item", item_code, "valuation_rate"))
	if rate <= 0:
		frappe.throw(_("Set the valuation rate of {0} or receive it by a purchase order").format(item_code))
	return rate


def _order_fields(order, item_code, km, receipt):
	if not order:
		return {
			"qty": flt(km),
			"received_qty": flt(km),
			"rate": _card_rate(item_code),
			"warehouse": _default_warehouse(item_code, receipt.company),
		}
	row = _order_row(order, item_code, km, receipt)
	qty = flt(km) / flt(row.conversion_factor or 1)
	return {
		"qty": qty,
		"received_qty": qty,
		"uom": row.uom,
		"conversion_factor": row.conversion_factor,
		"rate": row.rate,
		"purchase_order": order.name,
		"purchase_order_item": row.name,
		"warehouse": row.warehouse or _default_warehouse(item_code, receipt.company),
	}


@atomic
def receive_reel(
	barcode,
	item_code,
	km,
	purchase_receipt=None,
	supplier=None,
	company=None,
	purchase_order=None,
	manufacturer=None,
	nominal_km=None,
):
	_check_fiber_item(item_code)
	if flt(km) <= 0 and flt(nominal_km) <= 0:
		frappe.throw(_("Reel length must be positive"))
	if purchase_order and flt(nominal_km) <= 0:
		frappe.throw(_("Enter the manufacturer's length: the order and the invoice count reels by it"))
	booked = flt(nominal_km, 3) or flt(km, 3)
	reel_no = (barcode or "").strip() or new_reel_number()
	if frappe.db.exists("Batch", reel_no):
		frappe.throw(_("Reel {0} is already received").format(reel_no))
	order = _order(purchase_order)
	supplier = order.supplier if order else supplier
	found = purchase_receipt or (supplier and open_draft(supplier, purchase_order))
	receipt = _draft_receipt(found, supplier, company, order)
	line = _order_fields(order, item_code, booked, receipt)
	reel = frappe.get_doc(
		{
			"doctype": "Batch",
			"batch_id": reel_no,
			"item": item_code,
			"supplier": receipt.supplier,
			"qc_status": batch_qc.NEEDS,
			"reel_km": flt(nominal_km, 3),
			"measured_km": flt(km, 3),
			"needs_measurement": int(flt(km) <= 0),
			"awaiting_posting": 1,
			"batch_manufacturer": manufacturer or None,
			"batch_attributes": batch_attributes.as_rows({THICKNESS_ATTRIBUTE: fiber_thickness(item_code)}),
		}
	).insert(ignore_permissions=True)
	_add_line(
		receipt,
		{
			"item_code": item_code,
			"batch_no": reel.name,
			"use_serial_batch_fields": 1,
			**line,
		},
	)
	reel.db_set({"reference_doctype": "Purchase Receipt", "reference_name": receipt.name})
	return frappe._dict(
		receipt=receipt.name,
		reel=reel_no,
		rows=len(receipt.items),
		supplier=receipt.supplier,
		resumed=bool(found) and not purchase_receipt,
	)


def _like(row, line):
	return row.item_code == line["item_code"] and (row.purchase_order_item or None) == line.get(
		"purchase_order_item"
	)


def _add_line(receipt, line):
	sample = None if receipt.is_new() else next((row for row in receipt.items if _like(row, line)), None)
	if not sample:
		receipt.append("items", line)
		receipt.flags.ignore_permissions = True
		receipt.save()
		return
	copied = frappe.copy_doc(sample).as_dict()
	stock_qty = flt(line["qty"]) * flt(sample.conversion_factor or 1)
	row = receipt.append(
		"items",
		{
			**copied,
			**line,
			"name": None,
			"idx": None,
			"serial_and_batch_bundle": None,
			"stock_qty": stock_qty,
			"received_stock_qty": stock_qty,
			"amount": flt(line["qty"]) * flt(sample.rate),
			"base_amount": flt(line["qty"]) * flt(sample.base_rate),
		},
	)
	row.db_insert()
	receipt.db_set("total_qty", flt(receipt.total_qty) + flt(line["qty"]), notify=True)


@atomic
def drop_reel(purchase_receipt, reel):
	receipt = frappe.get_doc("Purchase Receipt", purchase_receipt)
	if receipt.docstatus != 0:
		frappe.throw(
			_("Purchase Receipt {0} is already submitted: the reel cannot be removed").format(receipt.name)
		)
	rows = [row for row in receipt.items if row.batch_no == reel]
	if not rows:
		frappe.throw(_("Reel {0} is not in Purchase Receipt {1}").format(reel, receipt.name))
	frappe.db.set_value("OTDR Measurement", {"serial_no": reel}, "serial_no", None, update_modified=False)
	[frappe.db.set_value("Purchase Receipt Item", row.name, "batch_no", None) for row in rows]
	frappe.delete_doc("Batch", reel, force=True, ignore_permissions=True)
	left = len(receipt.items) - len(rows)
	if not left:
		frappe.delete_doc("Purchase Receipt", receipt.name, force=True, ignore_permissions=True)
	else:
		[frappe.db.delete("Purchase Receipt Item", {"name": row.name}) for row in rows]
		receipt.db_set("total_qty", flt(receipt.total_qty) - sum(flt(row.qty) for row in rows), notify=True)
	previous = next(
		iter(
			frappe.get_all(
				"Purchase Receipt Item",
				filters={"parent": receipt.name, "batch_no": ("is", "set")},
				order_by="idx desc, creation desc",
				pluck="batch_no",
				limit=1,
			)
		),
		None,
	)
	return frappe._dict(
		receipt=receipt.name if left else None, rows=left, previous=previous if left else None
	)


def finish_receipt(purchase_receipt, supplier=None, purchase_order=None):
	rows = frappe.db.count("Purchase Receipt Item", {"parent": purchase_receipt})
	if rows <= MAX_ROWS_AT_ONCE:
		submit_receipt(purchase_receipt, supplier, purchase_order)
		return _("Purchase Receipt {0} submitted").format(purchase_receipt)
	if frappe.cache.get_value(_submitting_key(purchase_receipt)):
		frappe.throw(_("Purchase Receipt {0} is already being submitted").format(purchase_receipt))
	frappe.cache.set_value(_submitting_key(purchase_receipt), 1, expires_in_sec=SUBMIT_SECONDS)
	frappe.enqueue(
		submit_in_background,
		queue="long",
		timeout=SUBMIT_SECONDS,
		enqueue_after_commit=True,
		purchase_receipt=purchase_receipt,
		supplier=supplier,
		purchase_order=purchase_order,
	)
	return _("Purchase Receipt {0}: {1} reels are being submitted, this takes a few minutes").format(
		purchase_receipt, rows
	)


def submit_in_background(purchase_receipt, supplier=None, purchase_order=None):
	try:
		submit_receipt(purchase_receipt, supplier, purchase_order)
	except Exception as error:
		frappe.log_error(title=f"Purchase Receipt {purchase_receipt} not submitted")
		frappe.get_doc("Purchase Receipt", purchase_receipt).add_comment(
			"Comment", _("Not submitted: {0}").format(frappe.utils.strip_html(str(error)))
		)
	finally:
		frappe.cache.delete_value(_submitting_key(purchase_receipt))


@atomic
def submit_receipt(purchase_receipt, supplier=None, purchase_order=None):
	receipt = frappe.get_doc("Purchase Receipt", purchase_receipt)
	order = _order(purchase_order)
	_assert_same_batch(receipt, order.supplier if order else supplier, purchase_order)
	receipt.flags.ignore_permissions = True
	receipt.submit()
	return receipt.name
