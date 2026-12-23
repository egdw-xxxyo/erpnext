import frappe
from frappe.utils import cint


def _badge_owner(data):
	return frappe.db.get_value("Employee", {"attendance_device_id": (data or "").strip()}, "name")


def _app_scanner_of(employee):
	return frappe.db.get_value(
		"Scanner",
		{"employee": employee, "is_virtual": 1, "is_active": 1},
		["name", "workplace"],
		as_dict=True,
		order_by="name asc",
	)


def _handhelds(workplace):
	return frappe.get_all(
		"Scanner",
		filters={"fixed_workplace": 1, "is_active": 1, "is_virtual": 0, "workplace": workplace},
		pluck="name",
	)


def attach(app_scanner, workplace):
	[
		frappe.db.set_value("Scanner", name, {"relay_to": app_scanner, "employee": None})
		for name in _handhelds(workplace)
	]


def detach(app_scanner):
	[
		frappe.db.set_value("Scanner", name, "relay_to", None)
		for name in frappe.get_all("Scanner", filters={"relay_to": app_scanner}, pluck="name")
	]


def handhelds_of(app_scanner):
	return frappe.get_all(
		"Scanner",
		filters={"relay_to": app_scanner, "is_active": 1},
		fields=["name", "scanner_name"],
		order_by="scanner_name asc",
	)


def _live(target, workplace):
	row = (
		frappe.db.get_value("Scanner", target, ["is_active", "employee", "workplace"], as_dict=True)
		if target
		else None
	)
	return bool(row and cint(row.is_active) and row.employee and row.workplace == workplace)


def _hand_over(scanner, employee):
	from erpnext.devices.doctype.scanner.scanner_api import _clear_state

	app = _app_scanner_of(employee)
	if not app:
		frappe.db.set_value("Scanner", scanner.name, "relay_to", None)
		scanner.relay_to = None
		return scanner
	if app.workplace != scanner.workplace:
		detach(app.name)
		frappe.db.set_value("Scanner", app.name, "workplace", scanner.workplace)
		_clear_state(app.name)
	attach(app.name, scanner.workplace)
	return frappe.get_doc("Scanner", app.name)


def route(scanner, data):
	if not cint(scanner.get("fixed_workplace")) or cint(scanner.get("is_virtual")) or not scanner.workplace:
		return scanner
	owner = _badge_owner(data)
	if owner:
		return _hand_over(scanner, owner)
	if _live(scanner.relay_to, scanner.workplace):
		return frappe.get_doc("Scanner", scanner.relay_to)
	if scanner.relay_to:
		frappe.db.set_value("Scanner", scanner.name, "relay_to", None)
	return scanner
