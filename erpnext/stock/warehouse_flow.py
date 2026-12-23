import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import cint, flt, now_datetime, nowdate

from erpnext import get_company_currency
from erpnext.controllers.status_updater import get_allowance_for
from erpnext.manufacturing.flow import batch_qc, batches, measure
from erpnext.manufacturing.flow.engine import atomic
from erpnext.manufacturing.fo.labels import print_reel_label
from erpnext.stock.doctype.batch.batch import get_batch_qty

NAME = "Складський флоу"
COLLECTING = "collecting"
LINE = "line"

NEW_PIECE = "New Batch per Piece"
EXISTING = "Existing Stock"
ITEM_QTY = "Item Quantity"
ONE_PER_SCAN = "One per Scan"
GOOD = "Good"
REJECT = "Reject"

NEW = "CMD-WF-NEW"
SAVE = "CMD-WF-SAVE"
CANCEL = "CMD-WF-CANCEL"
UNDO = "CMD-WF-UNDO"
ABANDON = "CMD-WF-ABANDON"
RECEIVE = "CMD-WF-RECEIVE"
MOVE = "CMD-WF-MOVE"
WRITE_OFF = "CMD-WF-WRITE-OFF"
DISPOSE = "CMD-WF-DISPOSE"
PURCHASE = "CMD-WF-PURCHASE"
OPEN_ORDER = ("To Receive and Bill", "To Receive")
RECEIPT_FIELDS = ("purchase_order", "supplier")

ACTIONS = {
	RECEIVE: ("allow_receipt", "Receive into Stock"),
	MOVE: ("allow_transfer", "Move"),
	WRITE_OFF: ("allow_issue", "Write Off"),
	DISPOSE: ("allow_disposal", "Disposal Act"),
	PURCHASE: ("allow_purchase_receipt", "Purchase Receipt"),
}

COMMANDS = {
	NEW: ("Одиниця без штрихкоду", "Складський флоу: нова одиниця, номер партії видасть система"),
	SAVE: ("Зберегти рядок", "Складський флоу: додати відкритий рядок до переліку"),
	CANCEL: ("Скасувати рядок", "Складський флоу: не додавати відкритий рядок"),
	UNDO: ("Прибрати останній рядок", "Складський флоу: видалити з переліку останній доданий рядок"),
	ABANDON: ("Скасувати перелік", "Складський флоу: закрити перелік без жодних рухів по складу"),
	RECEIVE: ("Оприбуткувати", "Складський флоу: провести перелік прихідною накладною"),
	MOVE: ("Перемістити", "Складський флоу: перемістити перелік на склад годного / браку"),
	WRITE_OFF: ("Списати", "Складський флоу: списати перелік зі складу"),
	DISPOSE: ("Акт утилізації", "Складський флоу: скласти акт утилізації на перелік"),
	PURCHASE: (
		"Прихідна від постачальника",
		"Складський флоу: провести перелік прихідною накладною постачальника",
	),
}

STATES = [
	{"state": COLLECTING, "label": "Збір переліку", "is_initial": 1},
	{"state": LINE, "label": "Рядок відкрито"},
]

CONFIRM = "Перелік {count}, рядків: {lines}. Дію не можна скасувати з планшета."

TRANSITIONS = [
	(COLLECTING, NEW, LINE),
	(COLLECTING, UNDO, COLLECTING),
	(COLLECTING, RECEIVE, COLLECTING, CONFIRM),
	(COLLECTING, MOVE, COLLECTING, CONFIRM),
	(COLLECTING, WRITE_OFF, COLLECTING, CONFIRM),
	(COLLECTING, DISPOSE, COLLECTING, CONFIRM),
	(COLLECTING, PURCHASE, COLLECTING, CONFIRM),
	(COLLECTING, ABANDON, COLLECTING, "Закрити перелік {count} без руху по складу?"),
	(LINE, SAVE, COLLECTING),
	(LINE, CANCEL, COLLECTING),
]


def _line_field(key, label, fieldtype, **extra):
	return {
		"key": key,
		"label": label,
		"fieldtype": fieldtype,
		"show_in_app": 1,
		"app_editable": 1,
		"editable_in_states": LINE,
		**extra,
	}


CONTEXT_FIELDS = [
	{
		"key": "count",
		"label": "Перелік",
		"fieldtype": "Link",
		"link_doctype": "Warehouse Count",
		"show_in_app": 1,
	},
	{
		"key": "item_code",
		"label": "Номенклатура",
		"fieldtype": "Link",
		"link_doctype": "Item",
		"show_in_app": 1,
		"app_editable": 1,
		"preserve_on_switch": 1,
		"keep_on_timeout": 1,
		"editable_in_states": f"{COLLECTING}\n{LINE}",
		"description": "Для нових одиниць без штрихкоду номенклатури",
	},
	*(
		{
			"key": key,
			"label": label,
			"fieldtype": "Link",
			"link_doctype": doctype,
			"show_in_app": 1,
			"app_editable": 1,
			"preserve_on_switch": 1,
			"keep_on_timeout": 1,
			"editable_in_states": COLLECTING,
		}
		for key, label, doctype in (
			("purchase_order", "Замовлення постачальнику", "Purchase Order"),
			("supplier", "Постачальник", "Supplier"),
		)
	),
	{"key": "line", "label": "Відкритий рядок", "fieldtype": "Data", "show_in_app": 1},
	_line_field("qty", "Кількість", "Float"),
	_line_field("decision", "Рішення", "Select", options="Good\nReject"),
	_line_field("reason", "Причина браку", "Link", link_doctype="Disposal Reason"),
	_line_field("comment", "Коментар", "Data"),
]

LINE_KEYS = (
	"line",
	"line_item",
	"line_batch",
	"line_serial",
	"line_code",
	"line_new",
	"qty",
	"decision",
	"reason",
	"comment",
	batches.TEMPLATE,
)


def flow_of(workplace):
	name = workplace and frappe.db.get_value("Workplace", workplace, "warehouse_flow")
	return name if name and frappe.db.get_value("Warehouse Flow", name, "enabled") else None


def applies(workplace):
	return bool(flow_of(workplace))


def _flow(e):
	name = flow_of(e.workplace and e.workplace.name)
	if not name:
		frappe.throw(_("Workplace {0} has no warehouse flow").format(e.workplace and e.workplace.name))
	return frappe.get_cached_doc("Warehouse Flow", name)


def _reply(message, prompt=None, count=None):
	return {
		"message": message,
		"prompt": prompt,
		**({"target_doctype": "Warehouse Count", "target_document": count} if count else {}),
	}


def _command(e):
	return e.scan_type == "command" and e.doc.barcode_id


def _set(e, state, context):
	e.state.set(state, context)


def _without_line(context):
	return {key: value for key, value in measure.without_readings(context).items() if key not in LINE_KEYS}


def _group_items(group):
	return {
		*frappe.get_all(
			"Item",
			filters={"item_group": ("in", [group, *frappe.db.get_descendants("Item Group", group)])},
			pluck="name",
		)
	}


def check_item(flow, item_code):
	if frappe.get_cached_value("Item", item_code, "has_variants"):
		frappe.throw(_("{0} is a template: choose one of its variants").format(item_code))
	named = {row.item_code for row in flow.items}
	if not named and not flow.item_group:
		return item_code
	if item_code in named or (flow.item_group and item_code in _group_items(flow.item_group)):
		return item_code
	frappe.throw(_("{0} is not collected by flow {1}").format(item_code, flow.name))


def _item(item_code):
	return frappe.get_cached_value(
		"Item", item_code, ["item_name", "stock_uom", "has_batch_no", "has_serial_no"], as_dict=True
	)


def _count(context):
	name = context.get("count")
	return (
		frappe.get_doc("Warehouse Count", name)
		if name and frappe.db.get_value("Warehouse Count", name, "status") == "Collecting"
		else None
	)


def _new_count(e, flow):
	return frappe.get_doc(
		{
			"doctype": "Warehouse Count",
			"flow": flow.name,
			"company": flow.company,
			"workplace": e.workplace.name,
			"employee": e.scanner.employee,
		}
	).insert(ignore_permissions=True)


def _taken(count, code):
	return bool(count) and any(
		code in (row.batch_no, row.serial_no, row.batch_code) for row in count.items if code
	)


def _stock_qty(flow, item_code, batch_no):
	return flt(get_batch_qty(batch_no=batch_no, warehouse=flow.source_warehouse, item_code=item_code))


def _line_from_scan(e, flow, context):
	if flow.piece_mode == NEW_PIECE:
		if e.scan_type == "item":
			return None
		if e.scan_type in ("batch", "serial_no"):
			frappe.throw(
				_("{0} is already in the system: this flow takes new pieces only").format(e.doc.name)
			)
		code = str(e.data).strip()
		if frappe.db.exists("Batch", code):
			frappe.throw(_("Batch {0} already exists").format(code))
		return _new_piece(context, code)
	if e.scan_type == "batch" and flow.piece_mode == EXISTING:
		qty = _stock_qty(flow, e.doc.item, e.doc.name) if flow.source_warehouse else 0
		return {"line_item": e.doc.item, "line_batch": e.doc.name, "line_code": e.doc.name, "qty": qty}
	if e.scan_type == "serial_no" and flow.piece_mode == EXISTING:
		if flow.source_warehouse and e.doc.warehouse != flow.source_warehouse:
			frappe.throw(_("Serial No {0} is not in {1}").format(e.doc.name, flow.source_warehouse))
		return {"line_item": e.doc.item_code, "line_serial": e.doc.name, "line_code": e.doc.name, "qty": 1}
	if e.scan_type == "item":
		item = _item(e.doc.name)
		if flow.piece_mode == EXISTING and (item.has_batch_no or item.has_serial_no):
			frappe.throw(_("{0} is tracked by batch or serial number: scan that instead").format(e.doc.name))
		return {"line_item": e.doc.name, "qty": 1}
	frappe.throw(_("Scan a batch, a serial number or an item"))


def _new_piece(context, code=None):
	item_code = context.get("item_code")
	if not item_code:
		frappe.throw(_("Choose the item first, or scan its barcode"))
	if not _item(item_code).has_batch_no:
		frappe.throw(_("{0} has no batches: a new piece needs a batch").format(item_code))
	return {"line_item": item_code, "line_code": code, "line_new": 1, "qty": None}


def _needs_line(flow, line):
	return (
		cint(flow.ask_decision)
		or flow.inspection_template
		or flow.qty_source != ONE_PER_SCAN
		or line.get("line_new")
	)


def _title(line):
	return " · ".join(
		part
		for part in [
			line.get("line_item"),
			line.get("line_code") or (_("new batch") if line.get("line_new") else ""),
		]
		if part
	)


def _open(e, flow, context, line):
	if _taken(_count(context), line.get("line_code")):
		frappe.throw(_("{0} is already on the list").format(line.get("line_code")))
	check_item(flow, line["line_item"])
	opened = {
		**_without_line(context),
		**line,
		"line": _title(line),
		"decision": GOOD,
		"reason": None,
		**({batches.TEMPLATE: flow.inspection_template} if flow.inspection_template else {}),
	}
	if line.get("line_batch") and flow.inspection_template:
		batch_qc.check_inspectable(line["line_batch"])
	if not _needs_line(flow, line):
		return _save(e, flow, opened)
	_set(e, LINE, opened)
	return _reply(
		_("Line {0}").format(opened["line"]),
		_("Enter the quantity{0} and save the line").format(
			_(", the readings")
			if flow.inspection_template
			else _(", the decision")
			if cint(flow.ask_decision)
			else ""
		),
	)


def _reason(flow, context):
	reason = context.get("reason") or flow.default_reason
	if not reason:
		frappe.throw(_("Choose the reject reason"))
	if (
		cint(frappe.db.get_value("Disposal Reason", reason, "needs_comment"))
		and not (context.get("comment") or "").strip()
	):
		frappe.throw(_("Reason {0} needs a comment").format(reason))
	return reason


def _merge(count, line, qty):
	same = next(
		(
			row
			for row in count.items
			if row.item_code == line["line_item"]
			and not row.batch_no
			and not row.serial_no
			and not row.new_batch
			and row.decision == GOOD
		),
		None,
	)
	if same:
		same.qty = flt(same.qty) + qty
	return same


@atomic
def _save(e, flow, context):
	qty = flt(context.get("qty"))
	if qty <= 0:
		frappe.throw(_("Quantity must be greater than zero"))
	reject = cint(flow.ask_decision) and context.get("decision") == REJECT
	reason = _reason(flow, context) if reject else None
	count = _count(context) or _new_count(e, flow)
	_bind_source(flow, count, context)
	_check_room(count, context["line_item"], qty)
	inspected = bool(flow.inspection_template)
	merged = None if reject or inspected or flow.qty_source != ONE_PER_SCAN else _merge(count, context, qty)
	row = merged or _append(count, e, context, qty, reject, reason)
	verdict = _inspect(flow, row, context) if inspected else ""
	reject, reason = row.decision == REJECT, row.reason
	printed = (
		_label_now(e, flow, row) if row.new_batch and not row.batch_code and cint(flow.print_label) else ""
	)
	_totals(count, flow)
	count.save(ignore_permissions=True)
	_set(
		e,
		COLLECTING,
		{
			**_without_line(context),
			"count": count.name,
			"lines": len(count.items),
			"last_line": row.idx,
			"last_qty": qty,
		},
	)
	added = _("Added: {0} × {1}{2}").format(
		row.batch_no or _title(context),
		f"{qty:g}",
		f" · {_('reject', context='Warehouse Flow')}: {reason}" if reject else "",
	)
	return _reply(
		"\n".join(part for part in [added, verdict, printed] if part), _("Scan the next one"), count.name
	)


def _inspect(flow, row, context):
	if row.new_batch:
		_batch_for(flow, row)
	qi = frappe.new_doc("Quality Inspection")
	qi.update(
		{
			"inspection_type": "Incoming",
			"report_date": nowdate(),
			"sample_size": 1,
			"item_code": row.item_code,
			"batch_no": row.batch_no,
			"item_serial_no": row.serial_no,
			"quality_inspection_template": flow.inspection_template,
			"inspected_by": frappe.session.user,
			"measurement_source": "Manual",
			"remarks": _("Warehouse flow {0}").format(flow.name),
		}
	)
	qi.get_item_specification_details()
	values = measure.readings_of(context)
	absent = [
		reading.specification for reading in qi.readings if measure._blank(values.get(reading.specification))
	]
	if absent:
		frappe.throw(_("Enter the readings: {0}").format(", ".join(absent)))
	[measure._fill(reading, values[reading.specification]) for reading in qi.readings]
	qi.flags.ignore_permissions = True
	qi.flags.ignore_mandatory = True
	qi.insert()
	qi.submit()
	passed = qi.status == "Accepted"
	if row.batch_no:
		batch_qc.set_result(row.batch_no, passed)
	row.update(
		{
			"quality_inspection": qi.name,
			"decision": GOOD if passed else REJECT,
			"reason": None if passed else _reason(flow, context),
			"comment": None if passed else ((context.get("comment") or "").strip() or None),
		}
	)
	verdict = _("Passed", context="Batch") if passed else _("Failed", context="Batch")
	return f"{qi.name}: {verdict} ({batches.reading_text(qi)})"


def _purchase_order(name):
	if not name:
		return None
	order = frappe.get_cached_doc("Purchase Order", name)
	if order.docstatus != 1 or order.status not in OPEN_ORDER:
		frappe.throw(_("Purchase Order {0} is not open for receiving").format(name))
	return order


def _bind_source(flow, count, context):
	if not cint(flow.allow_purchase_receipt):
		return
	chosen = {key: context.get(key) or None for key in RECEIPT_FIELDS}
	order = _purchase_order(chosen["purchase_order"])
	chosen["supplier"] = order.supplier if order else chosen["supplier"]
	if not count.items:
		count.update(chosen)
		return
	if any((count.get(key) or None) != chosen[key] for key in RECEIPT_FIELDS):
		frappe.throw(
			_("List {0} is for {1}: finish or close it before switching the order or the supplier").format(
				count.name, count.purchase_order or count.supplier or _("no supplier")
			)
		)


def _room(order, item_code):
	allowance = flt(get_allowance_for(item_code)[0])
	return sum(
		(flt(row.qty) * (1 + allowance / 100) - flt(row.received_qty)) * flt(row.conversion_factor or 1)
		for row in order.items
		if row.item_code == item_code
	)


def _check_room(count, item_code, qty):
	if not count.purchase_order:
		return
	order = _purchase_order(count.purchase_order)
	if not any(row.item_code == item_code for row in order.items):
		frappe.throw(_("{0} is not in order {1}").format(item_code, order.name))
	left = _room(order, item_code) - sum(flt(row.qty) for row in count.items if row.item_code == item_code)
	if flt(qty, 3) > flt(left, 3):
		frappe.throw(
			_("Order {0} has only {1} {2} of {3} left to receive").format(
				order.name, f"{max(flt(left, 3), 0):g}", _item(item_code).stock_uom, item_code
			)
		)


def _label_now(e, flow, row):
	_batch_for(flow, row)
	return print_reel_label(row.batch_no, e.workplace and e.workplace.name)


def _append(count, e, context, qty, reject, reason):
	return count.append(
		"items",
		{
			"item_code": context["line_item"],
			"batch_no": context.get("line_batch"),
			"serial_no": context.get("line_serial"),
			"batch_code": context.get("line_code") if context.get("line_new") else None,
			"new_batch": cint(context.get("line_new")),
			"qty": qty,
			"uom": _item(context["line_item"]).stock_uom,
			"decision": REJECT if reject else GOOD,
			"reason": reason,
			"comment": ((context.get("comment") or "").strip() or None) if reject else None,
			"employee": e.scanner.employee,
			"added_on": now_datetime(),
		},
	)


def _decides(flow):
	return bool(cint(flow.ask_decision) or flow.inspection_template)


def _totals(count, flow):
	sums = {}
	for row in count.items:
		key = (row.item_name or row.item_code, row.uom, row.decision if _decides(flow) else None)
		sums[key] = sums.get(key, 0) + flt(row.qty)
	count.total_lines = len(count.items)
	count.totals = "\n".join(
		" · ".join(
			part for part in [item, _(decision.lower(), context="Warehouse Flow") if decision else ""] if part
		)
		+ f": {qty:g} {uom or ''}".rstrip()
		for (item, uom, decision), qty in sums.items()
	)


def _take_back(count, context):
	row = (
		next((row for row in count.items if row.idx == cint(context.get("last_line"))), None)
		or count.items[-1]
	)
	qty = flt(context.get("last_qty")) if context.get("last_line") else flt(row.qty)
	row.qty = flt(row.qty) - qty
	if row.qty <= 0:
		_forget_batch(row)
		count.set("items", [other for other in count.items if other is not row])
		[other.update({"idx": number}) for number, other in enumerate(count.items, 1)]
	return row, qty


@atomic
def _undo(e, flow, context):
	count = _count(context)
	if not count or not count.items:
		frappe.throw(_("The list is empty"))
	gone, qty = _take_back(count, context)
	_totals(count, flow)
	count.save(ignore_permissions=True)
	_set(e, COLLECTING, {**context, "lines": len(count.items), "last_line": None, "last_qty": None})
	return _reply(
		_("Removed: {0} × {1}").format(
			gone.batch_no or gone.serial_no or gone.batch_code or gone.item_name or gone.item_code, f"{qty:g}"
		),
		_("Scan the next one"),
		count.name,
	)


def _forget_batch(row):
	if (
		row.new_batch
		and row.batch_no
		and not frappe.db.exists("Stock Ledger Entry", {"batch_no": row.batch_no})
	):
		frappe.delete_doc("Batch", row.batch_no, force=True, ignore_permissions=True)
		row.batch_no = None


@atomic
def _abandon(e, context):
	count = _count(context)
	if count:
		[_forget_batch(row) for row in count.items]
		count.status = "Cancelled"
		count.save(ignore_permissions=True)
	_set(e, COLLECTING, {**_without_line(context), "count": None, "lines": 0})
	return _reply(_("List closed without stock movement"), _("Scan to start a new list"))


def _require(flow, *fields):
	missing = [_(flow.meta.get_label(field)) for field in fields if not flow.get(field)]
	if missing:
		frappe.throw(_("Flow {0} is missing: {1}").format(flow.name, ", ".join(missing)))


def _target(flow, row):
	return flow.reject_warehouse if row.decision == REJECT else flow.target_warehouse


def _check_targets(flow, count):
	_require(flow, "target_warehouse")
	if any(row.decision == REJECT for row in count.items):
		_require(flow, "reject_warehouse")


def _no_new(count):
	if any(row.new_batch for row in count.items):
		frappe.throw(_("The list has new pieces: they are not in stock yet, receive them first"))


def _batch_for(flow, row, supplier=None):
	if row.batch_no:
		if supplier:
			frappe.db.set_value("Batch", row.batch_no, "supplier", supplier)
		return row.batch_no
	code = row.batch_code or (make_autoname(f"{flow.batch_prefix}.#####") if flow.batch_prefix else None)
	if code and frappe.db.exists("Batch", code):
		frappe.throw(_("Batch {0} already exists").format(code))
	batch = frappe.get_doc(
		{
			"doctype": "Batch",
			"item": row.item_code,
			"supplier": supplier,
			**({"batch_id": code} if code else {}),
		}
	)
	meta = frappe.get_meta("Batch")
	batch.update(
		{
			key: value
			for key, value in {
				"qc_status": batch_qc.NEEDS if cint(flow.needs_qc) else None,
				"awaiting_posting": 1,
			}.items()
			if value and meta.has_field(key)
		}
	)
	batch.update(
		{
			key: value
			for key, value in {
				"disposal_reason": row.reason,
				"disposal_comment": row.comment,
			}.items()
			if meta.has_field(key) and row.decision == REJECT
		}
	)
	batch.insert(ignore_permissions=True)
	row.batch_no = batch.name
	return batch.name


def _line(row, **warehouses):
	return {
		"item_code": row.item_code,
		"qty": flt(row.qty),
		"batch_no": row.batch_no,
		"serial_no": row.serial_no,
		"use_serial_batch_fields": 1,
		**warehouses,
	}


def _entry(purpose, flow, count, rows):
	return frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": purpose,
			"purpose": purpose,
			"company": flow.company,
			"items": rows,
			"remarks": _("Warehouse flow {0}, list {1}").format(flow.name, count.name),
		}
	)


MAX_LINES_AT_ONCE = 100


def _post(entry):
	entry.flags.ignore_permissions = True
	entry.insert()
	label = _(entry.doctype)
	if len(entry.items) > MAX_LINES_AT_ONCE:
		frappe.enqueue(
			"erpnext.stock.warehouse_flow.submit_in_background",
			queue="long",
			timeout=3600,
			enqueue_after_commit=True,
			doctype=entry.doctype,
			name=entry.name,
		)
		return entry.name, _(
			"{0} {1} is being submitted in the background, lines: {2}. This takes a few minutes"
		).format(label, entry.name, len(entry.items))
	entry.submit()
	return entry.name, _("{0} {1} submitted, lines: {2}").format(label, entry.name, len(entry.items))


def submit_in_background(doctype, name):
	doc = frappe.get_doc(doctype, name)
	doc.flags.ignore_permissions = True
	try:
		doc.submit()
	except Exception as error:
		frappe.db.rollback()
		frappe.log_error(title=f"{doctype} {name} not submitted")
		doc.add_comment("Comment", _("Not submitted: {0}").format(frappe.utils.strip_html(str(error))))
		frappe.db.commit()


def _receive(flow, count):
	_check_targets(flow, count)
	[_batch_for(flow, row) for row in count.items if row.new_batch]
	return _post(
		_entry(
			"Material Receipt",
			flow,
			count,
			[_line(row, t_warehouse=_target(flow, row)) for row in count.items],
		)
	)


def _move(flow, count):
	_require(flow, "source_warehouse")
	_check_targets(flow, count)
	_no_new(count)
	rows = [
		_line(row, s_warehouse=flow.source_warehouse, t_warehouse=_target(flow, row))
		for row in count.items
		if _target(flow, row) != flow.source_warehouse
	]
	if not rows:
		frappe.throw(_("Nothing to move: every line stays in {0}").format(flow.source_warehouse))
	posted = _post(_entry("Material Transfer", flow, count, rows))
	if frappe.get_meta("Batch").has_field("rejected_from"):
		[
			frappe.db.set_value("Batch", row.batch_no, "rejected_from", flow.source_warehouse)
			for row in count.items
			if row.batch_no and row.decision == REJECT
		]
	return posted


def _write_off(flow, count):
	_require(flow, "source_warehouse")
	_no_new(count)
	return _post(
		_entry(
			"Material Issue",
			flow,
			count,
			[_line(row, s_warehouse=flow.source_warehouse) for row in count.items],
		)
	)


def _dispose(flow, count):
	_require(flow, "source_warehouse")
	_no_new(count)
	act = frappe.get_doc(
		{
			"doctype": "Disposal Act",
			"company": flow.company,
			"posting_date": nowdate(),
			"warehouse": flow.source_warehouse,
			"remarks": _("Warehouse flow {0}, list {1}").format(flow.name, count.name),
			"items": [
				{
					"item_code": row.item_code,
					"batch_no": row.batch_no,
					"qty": flt(row.qty),
					"uom": row.uom,
					"reason": row.reason or flow.default_reason,
					"comment": row.comment,
				}
				for row in count.items
			],
		}
	)
	act.insert(ignore_permissions=True)
	return act.name, _("Disposal Act {0} drafted, lines: {1}. Submit it to write the stock off").format(
		act.name, len(act.items)
	)


def _card_rate(item_code):
	rate = flt(frappe.db.get_value("Item", item_code, "valuation_rate"))
	if rate <= 0:
		frappe.throw(_("Set the valuation rate of {0} or receive it by a purchase order").format(item_code))
	return rate


def _order_line(order, row, taken):
	candidates = [line for line in order.items if line.item_code == row.item_code]
	allowance = flt(get_allowance_for(row.item_code)[0])
	fitting = next(
		(
			line
			for line in candidates
			if (flt(line.qty) * (1 + allowance / 100) - flt(line.received_qty))
			* flt(line.conversion_factor or 1)
			- taken.get(line.name, 0)
			>= flt(row.qty, 3)
		),
		None,
	)
	if not fitting:
		frappe.throw(
			_("Order {0} has no room left for line {1}").format(order.name, row.batch_no or row.item_code)
		)
	taken[fitting.name] = taken.get(fitting.name, 0) + flt(row.qty)
	factor = flt(fitting.conversion_factor or 1)
	return {
		"qty": flt(row.qty) / factor,
		"received_qty": flt(row.qty) / factor,
		"uom": fitting.uom,
		"conversion_factor": factor,
		"rate": fitting.rate,
		"purchase_order": order.name,
		"purchase_order_item": fitting.name,
		"warehouse": fitting.warehouse,
	}


def _free_line(flow, row):
	return {"qty": flt(row.qty), "received_qty": flt(row.qty), "rate": _card_rate(row.item_code)}


def _purchase(flow, count):
	order = _purchase_order(count.purchase_order)
	supplier = order.supplier if order else count.supplier
	if not supplier:
		frappe.throw(_("Choose a supplier or a purchase order before the first line"))
	if any(row.decision == REJECT for row in count.items):
		_require(flow, "reject_warehouse")
	taken = {}
	rows = [
		{
			"item_code": row.item_code,
			"batch_no": _batch_for(flow, row, supplier),
			"use_serial_batch_fields": 1,
			**(_order_line(order, row, taken) if order else _free_line(flow, row)),
		}
		for row in count.items
	]
	[
		line.update(
			{
				"warehouse": _target(flow, row)
				if row.decision == REJECT or not line.get("warehouse")
				else line["warehouse"]
			}
		)
		for line, row in zip(rows, count.items, strict=True)
	]
	missing = [line["item_code"] for line in rows if not line["warehouse"]]
	if missing:
		_require(flow, "target_warehouse")
	company = (order and order.company) or flow.company
	receipt = frappe.get_doc(
		{
			"doctype": "Purchase Receipt",
			"supplier": supplier,
			"company": company,
			"currency": order.currency if order else get_company_currency(company),
			"conversion_rate": order.conversion_rate if order else 1,
			"buying_price_list": order and order.buying_price_list,
			"posting_date": nowdate(),
			"remarks": _("Warehouse flow {0}, list {1}").format(flow.name, count.name),
			"items": rows,
		}
	)
	name, message = _post(receipt)
	[
		frappe.db.set_value(
			"Batch", row.batch_no, {"reference_doctype": "Purchase Receipt", "reference_name": name}
		)
		for row in count.items
		if row.new_batch
	]
	return name, message


DOERS = {RECEIVE: _receive, MOVE: _move, WRITE_OFF: _write_off, DISPOSE: _dispose, PURCHASE: _purchase}
RESULT_FIELD = {DISPOSE: "disposal_act", PURCHASE: "purchase_receipt"}


@atomic
def _finish(e, flow, context, command):
	field, action = ACTIONS[command]
	if not cint(flow.get(field)):
		frappe.throw(_("Flow {0} does not allow: {1}").format(flow.name, _(action)))
	count = _count(context)
	if not count or not count.items:
		frappe.throw(_("Nothing collected yet"))
	name, message = DOERS[command](flow, count)
	count.update(
		{
			"status": "Done",
			"action": action,
			"finished_on": now_datetime(),
			RESULT_FIELD.get(command, "stock_entry"): name,
		}
	)
	count.save(ignore_permissions=True)
	_set(e, COLLECTING, {**_without_line(context), "count": None, "lines": 0})
	return _reply(message, _("Scan to start a new list"), count.name)


def _set_item(e, flow, context):
	check_item(flow, e.doc.name)
	_set(e, COLLECTING, {**context, "item_code": e.doc.name})
	return _reply(
		_("Item: {0}").format(e.doc.name), _("Scan the piece label or press «Piece without barcode»")
	)


def collecting(e, flow, context):
	command = _command(e)
	if command in DOERS:
		return _finish(e, flow, context, command)
	if command == UNDO:
		return _undo(e, flow, context)
	if command == ABANDON:
		return _abandon(e, context)
	if command == NEW:
		if flow.piece_mode != NEW_PIECE:
			frappe.throw(_("Flow {0} takes stock that already has barcodes").format(flow.name))
		return _open(e, flow, context, _new_piece(context))
	if command:
		frappe.throw(_("Scan a batch, a serial number or an item"))
	line = _line_from_scan(e, flow, context)
	if line is None:
		return _set_item(e, flow, context)
	return _open(e, flow, context, line)


def line(e, flow, context):
	command = _command(e)
	if command == SAVE:
		return _save(e, flow, context)
	if command == CANCEL:
		_set(e, COLLECTING, _without_line(context))
		return _reply(_("Line cancelled"), _("Scan the next one"), context.get("count"))
	frappe.throw(_("Save or cancel line {0} first").format(context.get("line")))


HANDLERS = {COLLECTING: collecting, LINE: line}


def on_scan(e):
	if e.scan_type == "employee":
		e.set_employee(e.doc.name)
		return _reply(_("Signed in: {0}").format(e.doc.employee_name), _("Scan the first one"))
	context = dict(e.state.context or {})
	return HANDLERS[e.state.name or COLLECTING](e, _flow(e), context)


def on_measurement(e):
	frappe.throw(_("This post takes no measurements"))


def _view_line(row):
	return {
		"item_code": row.item_code,
		"item_name": row.item_name,
		"code": row.batch_no
		or row.serial_no
		or row.batch_code
		or (_("new batch") if row.new_batch else None),
		"qty": flt(row.qty),
		"uom": row.uom,
		"reject": row.decision == REJECT,
		"reason": row.reason,
	}


def session_panel(session):
	if session.script != NAME:
		return {}
	name = flow_of(session.workplace)
	if not name:
		return {}
	flow = frappe.get_cached_doc("Warehouse Flow", name)
	count = _count(session.context)
	return {
		"warehouse_count": {
			"flow": flow.name,
			"mode": _(flow.piece_mode),
			"ask_decision": int(_decides(flow)),
			"count": count.name if count else None,
			"lines": [_view_line(row) for row in reversed(count.items)] if count else [],
			"totals": (count.totals or "").splitlines() if count else [],
			"hidden_fields": [
				*([] if cint(flow.allow_purchase_receipt) else RECEIPT_FIELDS),
				*([] if cint(flow.ask_decision) else ["decision"]),
				*([] if _decides(flow) else ["reason", "comment"]),
			],
			"source": " · ".join(part for part in [count.purchase_order, count.supplier] if part)
			if count
			else None,
			"hidden_commands": [
				*(command for command, (field, _label) in ACTIONS.items() if not cint(flow.get(field))),
				*([NEW] if flow.piece_mode != NEW_PIECE else []),
			],
		}
	}


def flow():
	return {
		"name": NAME,
		"applies": applies,
		"states": STATES,
		"commands": TRANSITIONS,
		"context_fields": CONTEXT_FIELDS,
		"on_scan": on_scan,
		"on_measurement": on_measurement,
	}
