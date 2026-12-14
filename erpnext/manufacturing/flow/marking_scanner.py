import frappe
from frappe import _

from erpnext.manufacturing.flow import marking

MARKING = "marking"


def _keep(e, item_code):
	e.state.set(MARKING, {"base_item": item_code, "marked": marking.marked_count(item_code)})


def _reply(message, unit=None):
	return {
		"message": message,
		"prompt": _("Stick the label and scan it"),
		**({"target_doctype": "Production Unit", "target_document": unit} if unit else {}),
	}


def _login(e):
	e.set_employee(e.doc.name)
	return _reply(_("Signed in: {0}").format(e.doc.employee_name))


def _choose(e):
	item_code = e.get("item_code") or e.doc.name
	if item_code not in marking.markable_items():
		frappe.throw(_("{0} is not marked with unit numbers on any active route").format(item_code))
	_keep(e, item_code)
	return _reply(_("Marking {0}").format(item_code))


def _mark(e):
	item_code = e.state.context.get("base_item")
	if not item_code:
		frappe.throw(_("Choose what you are marking first"))
	previous = marking.mark(e.doc.name, item_code, e.scanner.employee)
	_keep(e, item_code)
	if previous == item_code:
		return _reply(_("{0} is already marked as {1}").format(e.doc.name, item_code), e.doc.name)
	changed = _("was {0}").format(previous) if previous else ""
	return _reply(
		"\n".join(
			filter(
				None,
				[
					f"{e.doc.name} → {item_code}",
					changed,
					_("Marked and free: {0}").format(marking.marked_count(item_code)),
				],
			)
		),
		e.doc.name,
	)


HANDLERS = {"employee": _login, "item": _choose, "production_unit": _mark}


def on_scan(e, state):
	handler = HANDLERS.get(e.scan_type)
	if not handler:
		frappe.throw(_("Scan a unit label"))
	return handler(e)
