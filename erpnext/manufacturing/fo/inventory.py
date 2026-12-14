import frappe
from frappe import _
from frappe.model.meta import get_field_precision
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import batch_attributes, batch_qc
from erpnext.manufacturing.flow.engine import atomic
from erpnext.manufacturing.fo import labels, reels
from erpnext.manufacturing.fo.reel_scanner import NO_BARCODE, SUBMIT
from erpnext.manufacturing.fo.scanner import CANCEL, DONE, _command, _reply

SCRIPT = "Інвентаризація FO"
STATE = "inventory"
PIECE = "piece"
KM = "km"
ENTRY = "receipt_entry"
COUNTED = "counted"
DEFAULT_REASON = "Довге зберігання"
MAX_ROWS_AT_ONCE = 100
REASONS = (
	(DEFAULT_REASON, 0),
	("Жовте волокно", 0),
	("Крихке волокно", 0),
	("Заломи", 0),
	("Інше", 1),
)


def _context(e):
	return dict(e.state.context or {})


def _keep(e, context):
	e.state.set(STATE, context)


def _require(context, *keys):
	labels_of = {
		"item_code": _("Fiber"),
		"warehouse": _("Fiber warehouse"),
		"reject_warehouse": _("Reject warehouse"),
	}
	missing = [labels_of.get(key, key) for key in keys if not context.get(key)]
	if missing:
		frappe.throw(_("Fill in first: {0}").format(", ".join(missing)))


def _company(context):
	return frappe.db.get_value("Warehouse", context.get("reject_warehouse"), "company")


def _in_draft(batch_no):
	return frappe.db.get_value(
		"Stock Entry Detail",
		{"batch_no": batch_no, "docstatus": ("<", 2)},
		"parent",
	)


def _new_piece(barcode, context):
	code = (barcode or "").strip() or reels.new_reel_number()
	if frappe.db.exists("Batch", code):
		counted = _in_draft(code)
		frappe.throw(
			_("Piece {0} is already counted in {1}").format(code, counted)
			if counted
			else _("Reel {0} is already received").format(code)
		)
	frappe.get_doc(
		{
			"doctype": "Batch",
			"batch_id": code,
			"item": context.get("item_code"),
			"qc_status": batch_qc.NEEDS,
			"batch_attributes": batch_attributes.as_rows(
				{reels.THICKNESS_ATTRIBUTE: context.get("thickness")}
			),
		}
	).insert(ignore_permissions=True)
	return code


def _draft(context):
	name = context.get(ENTRY)
	if name and frappe.db.get_value("Stock Entry", name, "docstatus") == 0:
		return frappe.get_doc("Stock Entry", name)
	return frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"purpose": "Material Receipt",
			"company": _company(context),
			"remarks": _("Fiber inventory"),
		}
	)


def _check_reason(context):
	reason = context.get("reason") or DEFAULT_REASON
	if (
		cint(frappe.db.get_value("Disposal Reason", reason, "needs_comment"))
		and not (context.get("comment") or "").strip()
	):
		frappe.throw(_("Reason {0} needs a comment").format(reason))
	return reason


def _qty_precision():
	return get_field_precision(frappe.get_meta("Stock Entry Detail").get_field("transfer_qty"))


@atomic
def commit_piece(context, km):
	_require(context, "item_code", "warehouse", "reject_warehouse")
	piece = context.get(PIECE)
	if not piece:
		frappe.throw(_("Scan the piece or print its label first"))
	km = flt(km, _qty_precision())
	if km <= 0:
		frappe.throw(_("Piece length must be positive"))
	keep = cint(context.get("keep"))
	reason = None if keep else _check_reason(context)
	warehouse = context.get("warehouse") if keep else context.get("reject_warehouse")
	draft = _draft(context)
	draft.append(
		"items",
		{
			"item_code": context.get("item_code"),
			"t_warehouse": warehouse,
			"qty": km,
			"batch_no": piece,
			"use_serial_batch_fields": 1,
		},
	)
	draft.flags.ignore_permissions = True
	draft.save()
	frappe.db.set_value(
		"Batch",
		piece,
		{
			"qc_status": batch_qc.PASSED if keep else batch_qc.FAILED,
			"rejected_from": None if keep else context.get("warehouse"),
			"disposal_reason": reason,
			"disposal_comment": None if keep else (context.get("comment") or None),
			"reference_doctype": "Stock Entry",
			"reference_name": draft.name,
		},
	)
	verdict = _("not for disposal") if keep else _("to disposal: {0}").format(reason)
	return (
		{
			**context,
			PIECE: None,
			KM: None,
			"keep": 0,
			"comment": None,
			ENTRY: draft.name,
			COUNTED: len(draft.items),
		},
		_("{0}: {1} km, {2}").format(piece, km, verdict),
	)


def _drop_piece(context):
	piece = context.get(PIECE)
	if piece and not _in_draft(piece):
		frappe.delete_doc("Batch", piece, ignore_permissions=True, force=True)
	return {**context, PIECE: None, KM: None}


def _submit(context):
	name = context.get(ENTRY)
	if not name:
		frappe.throw(_("Nothing counted yet"))
	draft = frappe.get_doc("Stock Entry", name)
	if len(draft.items) > MAX_ROWS_AT_ONCE:
		frappe.enqueue(
			"erpnext.manufacturing.fo.inventory.submit_in_background",
			queue="long",
			timeout=3600,
			enqueue_after_commit=True,
			entry=name,
		)
		return _("Stock Entry {0}: {1} pieces are being submitted, this takes a few minutes").format(
			name, len(draft.items)
		)
	draft.flags.ignore_permissions = True
	draft.submit()
	return _("Stock Entry {0} submitted: {1} pieces").format(name, len(draft.items))


def submit_in_background(entry):
	draft = frappe.get_doc("Stock Entry", entry)
	draft.flags.ignore_permissions = True
	try:
		draft.submit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Stock Entry {entry} not submitted")


def _workplace(e):
	return e.workplace and e.workplace.name


def _scan_piece(e, context, barcode):
	_require(context, "item_code")
	if context.get(PIECE):
		frappe.throw(_("Finish piece {0} first: measure it or enter the length").format(context.get(PIECE)))
	piece = _new_piece(barcode, context)
	printed = labels.print_reel_label(piece, _workplace(e), context.get("printer")) if barcode is None else ""
	_keep(e, {**context, PIECE: piece, KM: None})
	return {
		**_reply(
			"\n".join(part for part in [_("Piece {0}").format(piece), printed] if part),
			_("Measure it with the reflectometer or enter the length"),
		),
		"target_doctype": "Batch",
		"target_document": piece,
	}


def _done(e, context):
	next_context, message = commit_piece(context, context.get(KM))
	_keep(e, next_context)
	return _reply(message, _("Scan the next piece"))


def on_scan(e):
	if e.scan_type == "employee":
		e.set_employee(e.doc.name)
		return _reply(_("Signed in: {0}").format(e.doc.employee_name), _("Scan a piece"))
	context = _context(e)
	command = _command(e)
	if command == SUBMIT:
		message = _submit(context)
		_keep(e, {**_drop_piece(context), ENTRY: None, COUNTED: 0})
		return _reply(message, _("Scan a piece"))
	if command == CANCEL:
		_keep(e, _drop_piece(context))
		return _reply(_("Cancelled"), _("Scan a piece"))
	if command == DONE:
		return _done(e, context)
	if command == NO_BARCODE:
		return _scan_piece(e, context, None)
	if command:
		frappe.throw(_("Scan a piece"))
	if e.scan_type == "batch":
		frappe.throw(_("Piece {0} is already counted").format(e.doc.name))
	return _scan_piece(e, context, str(e.data))


def on_measurement(e):
	from erpnext.devices import otdr_target

	payload = e.get("payload") or {}
	workplace = _workplace(e)
	scanner = otdr_target.session_scanner(workplace, e.get("employee"))
	if not scanner:
		return {"status": "skipped", "reason": _("Open the inventory session on this workplace first")}
	frame = otdr_target.session_frame(scanner)
	context = dict(frame.get("context") or {})
	piece = context.get(PIECE)
	if not piece:
		return {"status": "skipped", "reason": _("Scan the piece or print its label first")}
	km = flt(payload.get("distance_km"), 3)
	next_context, message = commit_piece(context, km)
	otdr_target.save_frame(scanner, {**frame, "state": STATE, "context": next_context})
	return {
		"status": "ok",
		"serial_no": piece,
		"item_code": context.get("item_code"),
		"verdict": "Pass" if cint(context.get("keep")) else "Fail",
		"reason": message,
	}
