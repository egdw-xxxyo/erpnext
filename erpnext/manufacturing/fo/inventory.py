import frappe
from frappe import _
from frappe.model.meta import get_field_precision
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import batch_attributes, batch_qc
from erpnext.manufacturing.flow.engine import atomic
from erpnext.manufacturing.fo import labels, piece_session, reels
from erpnext.manufacturing.fo.reel_scanner import NO_BARCODE, SUBMIT
from erpnext.manufacturing.fo.scanner import CANCEL, DONE, _command, _reply

SCRIPT = "Інвентаризація FO"
STATE = "inventory"
PIECE_OPEN = "piece_open"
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
	e.state.set(PIECE_OPEN if piece_session.is_open(context, PIECE) else STATE, context)


def _require(context, *keys):
	labels_of = {
		"item_code": _("Fiber"),
		"warehouse": _("Fiber warehouse"),
		"reject_warehouse": _("Reject warehouse"),
	}
	missing = [labels_of.get(key, key) for key in keys if not context.get(key)]
	if missing:
		frappe.throw(_("Fill in first: {0}").format(", ".join(missing)))


def _fiber_warehouse(context):
	return context.get("warehouse") or frappe.db.get_value(
		"Item Default",
		{"parent": context.get("item_code"), "company": _company(context)},
		"default_warehouse",
	)


def _company(context):
	return frappe.db.get_value("Warehouse", context.get("reject_warehouse"), "company")


def _in_draft(batch_no):
	return frappe.db.get_value(
		"Stock Entry Detail",
		{"batch_no": batch_no, "docstatus": ("<", 2)},
		"parent",
	)


def _check_new(code):
	if frappe.db.exists("Batch", code):
		counted = _in_draft(code)
		frappe.throw(
			_("Piece {0} is already counted in {1}").format(code, counted)
			if counted
			else _("Reel {0} is already received").format(code)
		)
	return code


def _new_piece(context, km):
	code = _check_new(context.get(PIECE) or reels.new_reel_number())
	frappe.get_doc(
		{
			"doctype": "Batch",
			"batch_id": code,
			"item": context.get("item_code"),
			"qc_status": batch_qc.NEEDS,
			"measured_km": km,
			"awaiting_posting": 1,
			"batch_attributes": batch_attributes.as_rows(
				{reels.THICKNESS_ATTRIBUTE: reels.fiber_thickness(context.get("item_code"))}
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
def commit_piece(context, km, workplace=None):
	_require(context, "item_code", "reject_warehouse")
	if not piece_session.is_open(context, PIECE):
		frappe.throw(_("Scan the piece or press «New piece without barcode» first"))
	km = flt(km, _qty_precision())
	if km <= 0:
		frappe.throw(_("Piece length must be positive"))
	keep = cint(context.get("keep"))
	if keep and not context.get("warehouse"):
		frappe.throw(_("Choose the fiber warehouse: a piece not for disposal goes there"))
	reason = None if keep else _check_reason(context)
	piece = _new_piece(context, km)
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
			"rejected_from": None if keep else _fiber_warehouse(context),
			"disposal_reason": reason,
			"disposal_comment": None if keep else (context.get("comment") or None),
			"reference_doctype": "Stock Entry",
			"reference_name": draft.name,
		},
	)
	piece_session.link_measurement(context, piece)
	printed = "" if context.get(PIECE) else labels.print_reel_label(piece, workplace, context.get("printer"))
	verdict = _("not for disposal") if keep else _("to disposal: {0}").format(reason)
	return (
		{
			**piece_session.cleared(context, PIECE),
			"keep": 0,
			"comment": None,
			ENTRY: draft.name,
			COUNTED: len(draft.items),
		},
		"\n".join(part for part in [_("{0}: {1} km, {2}").format(piece, km, verdict), printed] if part),
	)


def _drop_piece(context):
	piece = context.get(PIECE)
	if piece and frappe.db.exists("Batch", piece) and not _in_draft(piece):
		frappe.delete_doc("Batch", piece, ignore_permissions=True, force=True)
	return piece_session.cleared(context, PIECE)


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
	if piece_session.is_open(context, PIECE):
		frappe.throw(
			_("Finish piece {0} first: measure it or enter the length").format(
				piece_session.title(context, PIECE)
			)
		)
	code = _check_new(barcode.strip()) if (barcode or "").strip() else None
	opened = piece_session.opened(context, PIECE, code)
	_keep(e, opened)
	return _reply(
		_("Piece {0}").format(piece_session.title(opened, PIECE)),
		_("Measure it, press «Apply measurement» or enter the length, then «Save piece»"),
	)


def _done(e, context):
	next_context, message = commit_piece(context, context.get(KM), _workplace(e))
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
	if command == piece_session.APPLY:
		applied, message = piece_session.apply_measurement(e, context, PIECE)
		_keep(e, applied)
		return _reply(message, _("Choose the decision and press «Save piece»"))
	if command:
		frappe.throw(_("Scan a piece"))
	if e.scan_type == "batch":
		frappe.throw(_("Piece {0} is already counted").format(e.doc.name))
	return _scan_piece(e, context, str(e.data))


def on_measurement(e):
	return piece_session.measured(e)
