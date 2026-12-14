import frappe
from frappe import _

from erpnext.manufacturing.flow.labels import print_labels

PURPOSE_RECEIVED = "Received"


def _setup(batch_no, workplace=None, chosen_printer=None):
	from erpnext.devices.label_resolution import resolve_label_template
	from erpnext.devices.printer_resolution import workplace_printer

	item_code = frappe.db.get_value("Batch", batch_no, "item")
	label = resolve_label_template(item_code, PURPOSE_RECEIVED) or {}
	printer = (
		chosen_printer
		or label.get("label_printer")
		or (workplace and workplace_printer(workplace, PURPOSE_RECEIVED))
	)
	return item_code, label.get("label_template"), printer


def _missing(item_code, template):
	return (
		_("no label of purpose {0} on item {1}").format(PURPOSE_RECEIVED, item_code)
		if not template
		else _("no printer: set it on the item label row or on the workplace")
	)


def print_reel_label(batch_no, workplace=None, chosen_printer=None):
	item_code, template, printer = _setup(batch_no, workplace, chosen_printer)
	if not template or not printer:
		return _("Label not printed: {0}").format(_missing(item_code, template))
	print_labels(template, printer, [batch_no])
	return _("Label {0} sent to {1}").format(template, printer)


@frappe.whitelist()
def reprint_reel_label(batch_no: str):
	frappe.has_permission("Batch", "read", batch_no, throw=True)
	item_code, template, printer = _setup(batch_no)
	if not template or not printer:
		frappe.throw(_("Label not printed: {0}").format(_missing(item_code, template)))
	print_labels(template, printer, [batch_no])
	return _("Label sent to {0}").format(printer)
