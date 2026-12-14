import frappe
from frappe import _
from frappe.utils import cint, now_datetime

MAX_ROLL = 1000
ROLL_DEFAULTS = ("production_unit_label_template", "production_unit_label_printer")


def print_labels(label_template, printer, names):
	from erpnext.devices.doctype.label_printer.label_printer import queue_print_job

	jobs = [
		queue_print_job(label_template, printer, reference_name=name, ignore_permissions=True)["print_job"]
		for name in names
	]
	[
		frappe.enqueue(
			"erpnext.devices.doctype.label_printer.label_printer.print_label",
			queue="short",
			enqueue_after_commit=True,
			print_job_name=job,
		)
		for job in jobs
	]
	return jobs


@frappe.whitelist()
def roll_defaults():
	return dict(
		zip(
			("label_template", "printer"),
			(frappe.defaults.get_user_default(value) for value in ROLL_DEFAULTS),
			strict=True,
		)
	)


def _marked_as(base_item):
	from erpnext.manufacturing.flow import marking

	if not base_item:
		return {}
	marking.check_markable(base_item)
	return {
		"base_item": base_item,
		"marked_by": frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name"),
		"marked_on": now_datetime(),
	}


def _free_unit(marked):
	return (
		frappe.get_doc({"doctype": "Production Unit", "status": "Free", **marked})
		.insert(ignore_permissions=True)
		.name
	)


def new_free_unit(base_item=None):
	return _free_unit(_marked_as(base_item))


@frappe.whitelist()
def make_unit_roll(count: int | str, label_template: str, printer: str, base_item: str | None = None):
	frappe.only_for(("Manufacturing Manager", "Manufacturing User", "System Manager"))
	count = cint(count)
	if not 0 < count <= MAX_ROLL:
		frappe.throw(_("Roll size must be between 1 and {0}").format(MAX_ROLL))
	if frappe.db.get_value("Label Template", label_template, "reference_doctype") != "Production Unit":
		frappe.throw(_("The label template must be made for Production Unit"))
	[
		frappe.defaults.set_user_default(key, value)
		for key, value in zip(ROLL_DEFAULTS, (label_template, printer), strict=True)
	]
	marked = _marked_as(base_item)
	names = [_free_unit(marked) for _i in range(count)]
	jobs = print_labels(label_template, printer, names)
	return {"first": names[0], "last": names[-1], "count": count, "jobs": len(jobs)}


def print_serial_label(serial_no, workplace):
	from erpnext.devices.label_resolution import PURPOSE_PASSED, resolve_label_template
	from erpnext.devices.printer_resolution import workplace_printer

	item_code = frappe.db.get_value("Serial No", serial_no, "item_code")
	otdr = frappe.db.get_value("Workplace", workplace, "otdr_configuration")
	label = resolve_label_template(item_code, PURPOSE_PASSED, otdr)
	printer = (label or {}).get("label_printer") or workplace_printer(workplace, PURPOSE_PASSED)
	if not label or not printer:
		return _("Label not printed: no label template or printer for {0}").format(item_code)
	print_labels(label["label_template"], printer, [serial_no])
	return _("Label sent to {0}").format(printer)


def print_stage_label(unit, row, label_template):
	from erpnext.devices.label_resolution import PURPOSE_PASSED
	from erpnext.devices.printer_resolution import workplace_printer

	reference = frappe.db.get_value("Label Template", label_template, "reference_doctype")
	name = unit.serial_no if reference == "Serial No" else unit.name
	printer = row.workplace and workplace_printer(row.workplace, PURPOSE_PASSED)
	if not name or not printer:
		return _("Label not printed: no printer on workplace {0}").format(row.workplace or "-")
	print_labels(label_template, printer, [name])
	return _("Label sent to {0}").format(printer)
