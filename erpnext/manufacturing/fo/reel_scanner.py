import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import batch_qc, batches
from erpnext.manufacturing.flow.measure import readings_of
from erpnext.manufacturing.fo import labels, piece_session, reels
from erpnext.manufacturing.fo.scanner import CANCEL, DONE, _command, _reply

RECEIVING = "receiving"
REEL_OPEN = "reel_open"
NOMINAL = "nominal_km"
PICK = "pick"
MEASURE = "measure"

SUBMIT = "CMD-FO-SUBMIT"
NO_BARCODE = "CMD-FO-NO-BARCODE"
DROP = "CMD-FO-DROP-REEL"
NO_MEASURE = "no_measure"
LAST = "last_reel"

COMMANDS = {
	SUBMIT: ("Додати на склад", "Приймання FO: провести прихідну накладну"),
	NO_BARCODE: ("Бобіна без штрихкоду", "Приймання FO: видати власний номер бобіни"),
	DROP: (
		"Скасувати збережену бобіну",
		"Приймання FO: прибрати останню збережену бобіну з чернетки прихідної",
	),
}

REEL = "reel"


def _keep(e, context):
	e.state.set(REEL_OPEN if piece_session.is_open(context, REEL) else RECEIVING, context)


def _item_code(context):
	order = context.get("purchase_order")
	return context.get("item_code") or (reels.order_fiber_item(order) if order else None)


def _check_source(context):
	if not _item_code(context):
		frappe.throw(_("Choose the fiber item first"))
	if not (context.get("supplier") or context.get("purchase_order")):
		frappe.throw(_("Choose a supplier"))


def _submit(e, context):
	if piece_session.is_open(context, REEL):
		frappe.throw(_("Finish or cancel reel {0} first").format(piece_session.title(context, REEL)))
	supplier, order = context.get("supplier"), context.get("purchase_order")
	supplier = supplier or (order and frappe.db.get_value("Purchase Order", order, "supplier"))
	receipt = context.get("receipt") or (supplier and reels.open_draft(supplier, order))
	if not receipt:
		frappe.throw(_("No reels scanned yet"))
	message = reels.finish_receipt(receipt, context.get("supplier"), order)
	_keep(e, {**piece_session.cleared(context, REEL), "receipt": None, "counted": 0})
	return _reply(message, _("Scan a reel"))


def _opened(context, barcode):
	_check_source(context)
	if piece_session.is_open(context, REEL):
		frappe.throw(
			_("Finish reel {0} first: measure it or enter the length").format(
				piece_session.title(context, REEL)
			)
		)
	if barcode and frappe.db.exists("Batch", barcode):
		frappe.throw(_("Reel {0} is already received").format(barcode))
	return piece_session.opened(context, REEL, barcode)


def _open(e, context, barcode):
	opened = _opened(context, barcode)
	_keep(e, opened)
	return _reply(
		_("Reel {0}").format(piece_session.title(opened, REEL)),
		_("Measure it, press «Apply measurement» or enter the length, then «Save reel»"),
	)


def _receive_unmeasured(e, context, barcode):
	if flt(context.get(NOMINAL)) <= 0:
		frappe.throw(_("Enter the manufacturer's length: without measurement the reel is received by it"))
	return _save(e, _opened(context, barcode))


def _finish(e, context):
	if not piece_session.is_open(context, REEL):
		frappe.throw(_("Scan the reel or press «New reel without barcode» first"))
	if flt(context.get(piece_session.KM)) <= 0:
		frappe.throw(_("Measure the reel or enter its length"))
	return _save(e, context)


def _drop(e, context):
	if piece_session.is_open(context, REEL):
		frappe.throw(_("Finish or cancel reel {0} first").format(piece_session.title(context, REEL)))
	reel, receipt = context.get(LAST), context.get("receipt")
	if not (reel and receipt):
		frappe.throw(_("No saved reel to remove"))
	left = reels.drop_reel(receipt, reel)
	_keep(e, {**context, LAST: left.previous, "receipt": left.receipt, "counted": left.rows})
	removed = _("Reel {0} removed from {1}").format(reel, receipt)
	rest = (
		_("{0} reels left in it").format(left.rows)
		if left.receipt
		else _("The draft was empty and is deleted")
	)
	return _reply(f"{removed}. {rest}", _("Scan a reel"))


def _save(e, context):
	item_code = _item_code(context)
	done = reels.receive_reel(
		context.get(REEL),
		item_code,
		context.get(piece_session.KM),
		purchase_receipt=context.get("receipt"),
		supplier=context.get("supplier"),
		purchase_order=context.get("purchase_order"),
		company=e.workplace and e.workplace.company,
		manufacturer=context.get("manufacturer"),
		nominal_km=context.get(NOMINAL),
	)
	piece_session.link_measurement(context, done.reel)
	printed = (
		""
		if context.get(REEL)
		else labels.print_reel_label(done.reel, e.workplace and e.workplace.name, context.get("printer"))
	)
	_keep(
		e,
		{
			**piece_session.cleared(context, REEL),
			"receipt": done.receipt,
			"supplier": done.supplier,
			"item_code": item_code,
			"counted": done.rows,
			LAST: done.reel,
		},
	)
	resumed = _("Draft {0} continued").format(done.receipt) if done.resumed else ""
	counted = _("Reel {0} added, {1} in {2}").format(done.reel, done.rows, done.receipt)
	lengths = _lengths(flt(context.get(NOMINAL), 3), flt(context.get(piece_session.KM), 3))
	return {
		**_reply(
			"\n".join(part for part in [resumed, counted, lengths, printed] if part),
			_("Scan the next reel"),
		),
		"target_doctype": "Batch",
		"target_document": done.reel,
	}


def _lengths(nominal, actual):
	if not nominal:
		return ""
	if not actual:
		return _("Manufacturer {0} km, not measured yet").format(nominal)
	gap = flt(actual - nominal, 3)
	return _("Manufacturer {0} km, actual {1} km ({2} km)").format(
		nominal, actual, f"{gap:+g}" if gap else "0"
	)


def receiving(e):
	command = _command(e)
	context = dict(e.state.context or {})
	if command == SUBMIT:
		return _submit(e, context)
	if command == DONE:
		return _finish(e, context)
	if command == DROP:
		return _drop(e, context)
	if command == CANCEL:
		_keep(e, piece_session.cleared(context, REEL))
		return _reply(_("Cancelled"), _("Scan a reel"))
	if command == piece_session.APPLY:
		applied, message = piece_session.apply_measurement(e, context, REEL)
		_keep(e, applied)
		return _reply(message, _("Check it and press «Save reel»"))
	if e.scan_type == "batch":
		frappe.throw(_("Reel {0} is already received").format(e.doc.name))
	if command and command != NO_BARCODE:
		frappe.throw(_("Scan a reel"))
	barcode = None if command == NO_BARCODE else str(e.data).strip() or None
	if cint(context.get(NO_MEASURE)):
		return _receive_unmeasured(e, context, barcode)
	return _open(e, context, barcode)


def on_measurement(e):
	return piece_session.measured(e)


def _workplace(e):
	if not e.workplace:
		frappe.throw(_("The scanner has no workplace"))
	return e.workplace.name


def pick(e):
	if e.scan_type != "batch":
		frappe.throw(_("Scan the fiber reel"))
	batch_qc.check_inspectable(e.doc.name)
	found = batches.inspection_stage(e.doc.item, _workplace(e))
	e.state.set(MEASURE, {"reel": e.doc.name, batches.TEMPLATE: found.stage.inspection_template})
	return _reply(_("Reel {0}").format(e.doc.name), _("Enter the readings and finish"))


def measure(e):
	command = _command(e)
	reel = e.state.context.get("reel")
	if command == CANCEL:
		e.state.set(PICK, {})
		return _reply(_("Cancelled"), _("Scan the fiber reel"))
	if command != DONE:
		frappe.throw(_("Enter the readings and finish"))
	result = batches.record(reel, _workplace(e), readings_of(e.state.context))
	e.state.set(PICK, {})
	verdict = _("Passed", context="Batch") if result.passed else _("Failed", context="Batch")
	return {
		**_reply(
			"\n".join([f"{reel}: {verdict}", batches.reading_text(result.inspection), *result.notes]),
			_("Scan the fiber reel"),
		),
		"target_doctype": "Batch",
		"target_document": reel,
	}


HANDLERS = {RECEIVING: receiving, REEL_OPEN: receiving, PICK: pick, MEASURE: measure}


def _login(e):
	e.set_employee(e.doc.name)
	return _reply(_("Signed in: {0}").format(e.doc.employee_name), _("Scan a reel"))


def on_scan(e, state):
	if e.scan_type == "employee":
		return _login(e)
	return HANDLERS[state](e)
