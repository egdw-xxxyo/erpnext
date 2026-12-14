import frappe
from frappe import _
from frappe.utils import flt

from erpnext.devices.otdr_measurement_api import _assert_workplace_allowed, record_measurement
from erpnext.devices.scanner_session_api import _assert_scanner_mine

SITE_FLAG = "otdr_simulator"
FILENAME = "simulated.sor"


def enabled():
	return bool(frappe.conf.get(SITE_FLAG))


@frappe.whitelist(methods=["GET"])
def is_enabled():
	return enabled()


def _trace(loss_db, distance_km):
	summary = {"end_to_end_loss_db": flt(loss_db)}
	length = {"fiber_length_km": flt(distance_km)} if distance_km not in (None, "") else {}
	return {"Simulated": True, "Summary": {**summary, **length}}


@frappe.whitelist(methods=["POST"])
def simulate_measurement(
	scanner: str | None = None,
	serial_no: str | None = None,
	loss_db: str | float | None = None,
	distance_km: str | float | None = None,
):
	if not enabled():
		frappe.throw(_("OTDR simulator is disabled on this site"), frappe.PermissionError)
	row = _assert_scanner_mine(scanner)
	if not row.workplace:
		frappe.throw(_("Scanner {0} has no workplace").format(row.name))
	if not row.employee:
		frappe.throw(_("Scan the employee badge on scanner {0} first").format(row.name))
	if loss_db in (None, ""):
		frappe.throw(_("Enter the loss"))
	_assert_workplace_allowed(row.workplace, row.employee)
	return record_measurement(
		row.workplace,
		row.employee,
		(serial_no or "").strip() or None,
		FILENAME,
		None,
		_trace(loss_db, distance_km),
	)
