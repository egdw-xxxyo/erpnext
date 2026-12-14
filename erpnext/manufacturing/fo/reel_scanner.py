import frappe
from frappe import _

from erpnext.manufacturing.flow import batch_qc, batches
from erpnext.manufacturing.flow.measure import readings_of
from erpnext.manufacturing.fo import labels, reels
from erpnext.manufacturing.fo.scanner import CANCEL, DONE, _command, _reply

RECEIVING = "receiving"
PICK = "pick"
MEASURE = "measure"

SUBMIT = "CMD-FO-SUBMIT"
NO_BARCODE = "CMD-FO-NO-BARCODE"

COMMANDS = {
	SUBMIT: ("Додати на склад", "Приймання FO: провести прихідну накладну"),
	NO_BARCODE: ("Бобіна без штрихкоду", "Приймання FO: видати власний номер бобіни"),
}

PARAMS = ("purchase_order", "supplier", "item_code", "km", "thickness", "manufacturer", "printer")


def _keep(e, **context):
	e.state.set(RECEIVING, {**{key: e.state.context.get(key) for key in PARAMS}, **context})


def _item_code(context):
	order = context.get("purchase_order")
	return context.get("item_code") or (reels.order_fiber_item(order) if order else None)


def _params(e):
	context = e.state.context
	if not _item_code(context) or not context.get("km"):
		frappe.throw(_("Choose the fiber item and the reel length first"))
	return context


def _submit(e, context):
	supplier, order = context.get("supplier"), context.get("purchase_order")
	supplier = supplier or (order and frappe.db.get_value("Purchase Order", order, "supplier"))
	receipt = context.get("receipt") or (supplier and reels.open_draft(supplier, order))
	if not receipt:
		frappe.throw(_("No reels scanned yet"))
	message = reels.finish_receipt(receipt, context.get("supplier"), order)
	_keep(e)
	return _reply(
		message,
		_("Continue with {0}, {1} km?").format(_item_code(context), context.get("km")),
	)


def receiving(e):
	command = _command(e)
	context = _params(e)
	if command == SUBMIT:
		return _submit(e, context)
	if e.scan_type == "batch":
		frappe.throw(_("Reel {0} is already received").format(e.doc.name))
	if command and command != NO_BARCODE:
		frappe.throw(_("Scan a reel"))
	barcode = None if command == NO_BARCODE else str(e.data).strip()
	item_code = _item_code(context)
	done = reels.receive_reel(
		barcode,
		item_code,
		context.get("km"),
		purchase_receipt=context.get("receipt"),
		supplier=context.get("supplier"),
		purchase_order=context.get("purchase_order"),
		company=e.workplace and e.workplace.company,
		thickness=context.get("thickness"),
		manufacturer=context.get("manufacturer"),
	)
	_keep(e, receipt=done.receipt, supplier=done.supplier, item_code=item_code)
	counted = _("Reel {0} added, {1} in {2}").format(done.reel, done.rows, done.receipt)
	resumed = _("Draft {0} continued").format(done.receipt) if done.resumed else ""
	added = "\n".join(part for part in [resumed, counted] if part)
	return {
		**_reply(
			f"{added}\n{labels.print_reel_label(done.reel, e.workplace and e.workplace.name, context.get('printer'))}"
			if barcode is None
			else added,
			_("Scan the next reel"),
		),
		"target_doctype": "Batch",
		"target_document": done.reel,
	}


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


HANDLERS = {RECEIVING: receiving, PICK: pick, MEASURE: measure}


def _login(e):
	e.set_employee(e.doc.name)
	return _reply(_("Signed in: {0}").format(e.doc.employee_name), _("Scan a reel"))


def on_scan(e, state):
	if e.scan_type == "employee":
		return _login(e)
	return HANDLERS[state](e)
