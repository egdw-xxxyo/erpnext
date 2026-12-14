import frappe
from frappe import _
from frappe.utils import flt

TARGET_KEYS = (("unit", "Production Unit"), ("piece", "Batch"), ("reel", "Batch"))
SESSION_MODE = "session"
SPOOL_MODE = "spool"


def _last_active(scanner):
	from erpnext.devices.doctype.scanner.scanner_api import _last_active_key

	return flt(frappe.cache().get_value(_last_active_key(scanner)))


def session_scanner(workplace, employee):
	if not (workplace and employee):
		return None
	names = frappe.get_all(
		"Scanner", filters={"workplace": workplace, "employee": employee, "is_active": 1}, pluck="name"
	)
	return max(names, key=_last_active, default=None)


def session_frame(scanner):
	from erpnext.devices.doctype.scanner.scanner_api import _load_state
	from erpnext.devices.scanner_session_api import _scanner_row, _state_timeout

	return _load_state(scanner, _state_timeout(_scanner_row(scanner))) or {}


def save_frame(scanner, frame):
	from erpnext.devices.doctype.scanner.scanner_api import _save_state
	from erpnext.devices.scanner_session_api import (
		_publish_session_update,
		_read_session,
		_scanner_row,
		_state_timeout,
	)

	row = _scanner_row(scanner)
	_save_state(scanner, frame, _state_timeout(row))
	_publish_session_update(scanner, _read_session(_scanner_row(scanner)))


def _target_of(context):
	return next(
		((key, doctype, context.get(key)) for key, doctype in TARGET_KEYS if context.get(key)),
		None,
	)


def _workplace_unit(workplace):
	from erpnext.manufacturing.fo.otdr import unit_on

	unit = unit_on(workplace)
	return ("unit", "Production Unit", unit) if unit else None


def _title(doctype, name):
	if doctype == "Production Unit":
		found = frappe.db.get_value(doctype, name, ["item_code", "current_operation"], as_dict=True) or {}
		return found.get("item_code"), found.get("current_operation")
	return frappe.db.get_value(doctype, name, "item"), None


def target(workplace, employee):
	scanner = session_scanner(workplace, employee)
	frame = session_frame(scanner) if scanner else {}
	found = _target_of(frame.get("context") or {}) or _workplace_unit(workplace)
	if not found:
		return {"scanner": scanner, "state": frame.get("state")}
	key, doctype, name = found
	item_code, step = _title(doctype, name)
	return {
		"scanner": scanner,
		"state": frame.get("state"),
		"kind": key,
		"doctype": doctype,
		"code": name,
		"item_code": item_code,
		"step": step,
	}


def session_unit(workplace, employee):
	found = target(workplace, employee)
	return found.get("code") if found.get("doctype") == "Production Unit" else None


def mode(workplace):
	from erpnext.devices.doctype.scanner.scanner_api import _get_workplace_script

	script = _get_workplace_script(workplace)
	return SESSION_MODE if script and script.name in session_scripts() else SPOOL_MODE


def session_scripts():
	from erpnext.devices.scripts.fo_reel_workplace_v1 import RECEIVING_SCRIPT
	from erpnext.manufacturing.flow.post_flow import NAME as POST_FLOW
	from erpnext.manufacturing.fo.inventory import SCRIPT as INVENTORY

	return (POST_FLOW, INVENTORY, RECEIVING_SCRIPT)


@frappe.whitelist(methods=["GET"])
def otdr_target(workplace: str | None = None):
	from erpnext.devices.otdr_measurement_api import _assert_workplace_allowed, _session_employee

	if not workplace:
		frappe.throw(_("Workplace is required"))
	employee = _session_employee()
	_assert_workplace_allowed(workplace, employee)
	return {"mode": mode(workplace), **target(workplace, employee)}
