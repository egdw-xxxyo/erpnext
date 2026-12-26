from concurrent.futures import ThreadPoolExecutor

import frappe
from frappe import _
from frappe.translate import get_user_lang
from frappe.utils import add_days, now_datetime

from erpnext.devices import printer_resolution
from erpnext.devices.label_resolution import PURPOSE_PASSED, resolve_label_template
from erpnext.manufacturing.flow import actions, requirements, routes

FRESH = "fresh"
CACHED = "cached"
KNOWN = "known"
SETTINGS = "settings"

STATUS_TTL = 45
PROBE_TIMEOUT = 2
LIVE = ("Queued", "Printing", "Printed")
NUMBERED = ("Production Unit", "Serial No")
BROKEN = ("Failed", "Cancelled")
JOB_FIELDS = [
	"name",
	"status",
	"label_template",
	"label_size",
	"label_printer",
	"reference_doctype",
	"reference_name",
	"printer_substitution",
	"error_message",
	"workplace",
	"creation",
]


def _simulating():
	return isinstance(frappe.flags.flow_trace, list)


def _status_key(printer):
	return f"label_printer_status:{printer}"


def _probe(address):
	from erpnext.devices.doctype.label_printer.label_printer import is_printer_reachable

	return is_printer_reachable(address.ip_address, address.port, timeout=PROBE_TIMEOUT)


def _remember(printer, online):
	frappe.cache().set_value(
		_status_key(printer), "online" if online else "offline", expires_in_sec=STATUS_TTL
	)
	return online


def _online(printer, look):
	address = frappe.db.get_value(
		"Label Printer", printer, ["mock_printing", "ip_address", "port"], as_dict=True
	)
	if look == SETTINGS or _simulating() or address.mock_printing:
		return True
	known = None if look == FRESH else frappe.cache().get_value(_status_key(printer), expires=True)
	if known or look == KNOWN:
		return known != "offline"
	return _remember(printer, _probe(address))


def problem(printer, label_size, look=KNOWN):
	found = printer_resolution.printer_state_problems(printer, label_size)
	if found:
		return found[0]["message"]
	return None if _online(printer, look) else _("Printer {0} is not responding").format(printer)


def check(printer, label_size):
	trouble = problem(printer, label_size, FRESH)
	if trouble:
		frappe.throw(trouble)


def _label(label_template, label_printer=None, item_code=None):
	return frappe._dict(
		label_template=label_template,
		label_printer=label_printer,
		label_size=label_template and frappe.db.get_value("Label Template", label_template, "label_size"),
		item_code=item_code,
	)


def item_label(item_code, workplace):
	otdr = workplace and frappe.db.get_value("Workplace", workplace, "otdr_configuration")
	found = resolve_label_template(item_code, PURPOSE_PASSED, otdr) or {}
	return _label(found.get("label_template"), found.get("label_printer"), item_code)


def planned_label(label_template, item_code=None, workplace=None):
	if label_template:
		return _label(label_template)
	if not item_code or not frappe.get_cached_value("Item", item_code, "has_serial_no"):
		return None
	return item_label(item_code, workplace)


def _substitution(workplace, label_size):
	rows = frappe.get_all(
		"Printer Substitution",
		filters={"workplace": workplace, "label_size": label_size, "ended_on": ("is", "not set")},
		fields=["name", "label_printer", "own_printer", "production_shift"],
		order_by="creation desc",
	)
	return next((row for row in rows if _shift_open(row.production_shift)), None)


def _shift_open(shift):
	return frappe.db.get_value("Production Shift", shift, "status") == "Open"


def _own_printer(workplace, label):
	return label.label_printer or printer_resolution.workplace_printer(workplace, PURPOSE_PASSED)


def _place(workplace, label):
	own = _own_printer(workplace, label)
	temporary = _substitution(workplace, label.label_size)
	return frappe._dict(
		own=own,
		printer=temporary.label_printer if temporary else own,
		substitution=temporary.name if temporary else None,
	)


def _trouble(workplace, label, printer, look):
	if not label.label_template:
		return _("Item {0} has no label template for finished units").format(label.item_code)
	if not printer:
		return printer_resolution.printer_problems(workplace, PURPOSE_PASSED)[0]["message"]
	return problem(printer, label.label_size, look)


def _optional():
	return frappe.flags.flow_event == actions.MEASURED


def print_for_post(label, name, workplace):
	from erpnext.devices.doctype.label_printer.label_printer import queue_print_job

	place = _place(workplace, label)
	trouble = _trouble(workplace, label, place.printer, FRESH)
	if trouble and not _optional():
		frappe.throw(_("The label will not print, so the step is not done: {0}").format(trouble))
	if not label.label_template or not place.printer:
		return _("Label not printed: {0}").format(trouble)
	job = queue_print_job(label.label_template, place.printer, reference_name=name, ignore_permissions=True)[
		"print_job"
	]
	frappe.db.set_value(
		"Print Job",
		job,
		{"workplace": workplace, "printer_substitution": place.substitution},
		update_modified=False,
	)
	_enqueue(job)
	return (
		_("Label not printed: {0}").format(trouble)
		if trouble
		else _("Label sent to {0}").format(place.printer)
	)


def _enqueue(job):
	frappe.enqueue(
		"erpnext.manufacturing.flow.printing.send",
		queue="short",
		enqueue_after_commit=True,
		print_job_name=job,
	)


def send(print_job_name):
	from erpnext.devices.doctype.label_printer.label_printer import print_label

	if not frappe.db.exists("Print Job", print_job_name):
		return None
	frappe.local.lang = get_user_lang()
	try:
		return print_label(print_job_name)
	except Exception:
		_tell_post(frappe.db.get_value("Print Job", print_job_name, "workplace"))
		raise


def _tell_post(workplace):
	from erpnext.devices import scanner_session_api as api

	for scanner in frappe.get_all(
		"Scanner", filters={"workplace": workplace, "employee": ("is", "set")}, pluck="name"
	):
		try:
			api._publish_session_update(scanner, api._read_session(api._scanner_row(scanner)))
		except Exception:
			frappe.logger("label_printer").warning(f"no session update for {scanner}", exc_info=True)


def _jobs(workplace, **filters):
	since = frappe.flags.flow_simulation_started if _simulating() else add_days(now_datetime(), -1)
	return frappe.get_all(
		"Print Job",
		filters={"workplace": workplace, "creation": (">=", since), **filters},
		fields=JOB_FIELDS,
		order_by="creation asc",
	)


def unconfirmed(workplace):
	if not workplace:
		return []
	rows = _jobs(
		workplace,
		printer_substitution=("is", "set"),
		scanned_on=("is", "not set"),
		reference_doctype=("in", NUMBERED),
		status=("in", LIVE),
	)
	return [
		row
		for row in rows
		if _shift_open(
			frappe.db.get_value("Printer Substitution", row.printer_substitution, "production_shift")
		)
	]


def _printed_later(job):
	return frappe.db.exists(
		"Print Job",
		{
			"label_template": job.label_template,
			"reference_name": job.reference_name,
			"status": "Printed",
			"creation": (">", job.creation),
		},
	)


def failed(workplace):
	rows = _jobs(workplace, status=("in", BROKEN), error_message=("is", "set"))
	return [row for row in rows if not _printed_later(row)]


def _is_label(e, unit, job):
	return bool(e.get("doc")) and (
		e.doc.name == job.reference_name
		or (job.reference_doctype == "Production Unit" and unit == job.reference_name)
	)


def confirm(e, unit, waiting):
	job = next((row for row in waiting if _is_label(e, unit, row)), None)
	if not job:
		return None
	frappe.db.set_value("Print Job", job.name, "scanned_on", now_datetime())
	return job.reference_name


def _due(route, stage, items, workplace):
	return [
		label
		for item in items
		for label in actions.planned_labels(route, stage.operation, item_code=item, workplace=workplace)
	]


def _bom_items(route):
	return list(
		dict.fromkeys(
			frappe.get_cached_value("BOM", bom, "item") for bom in routes.route_boms(route, is_active=1)
		)
	)


def _of_unit(workplace, unit_name):
	from erpnext.manufacturing.flow import engine

	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	if not row:
		return None
	return _due(unit.route, routes.stage(unit.route, row.stage_no), [unit.item_code], workplace)


def _of_post(workplace):
	return [
		label
		for route in frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
		for stages in [routes.served_stages(route, workplace)]
		if stages
		for items in [_bom_items(route)]
		for stage in stages
		for label in _due(route, stage, items, workplace)
	]


def _places(printers):
	rows = frappe.get_all(
		"Workplace Printer",
		filters={"parenttype": "Workplace", "label_printer": ("in", printers or [""])},
		fields=["label_printer", "parent"],
		order_by="parent asc",
	)
	return {
		printer: ", ".join(dict.fromkeys(row.parent for row in rows if row.label_printer == printer))
		for printer in printers
	}


def _view(workplace, label, look):
	place = _place(workplace, label)
	trouble = _trouble(workplace, label, place.printer, look)
	if not trouble and not place.substitution:
		return None
	return {
		"label_size": label.label_size,
		"printer": place.printer,
		"place": _places([place.printer])[place.printer] if place.printer else "",
		"own": place.own,
		"substitute": bool(place.substitution),
		"own_ready": bool(
			place.substitution and place.own and not problem(place.own, label.label_size, look)
		),
		"problem": trouble,
		"can_choose": bool(label.label_template),
	}


def session_panel(session):
	from erpnext.manufacturing.flow import post_flow

	if session.script != post_flow.NAME or not session.workplace:
		return {}
	unit = session.linked("Production Unit")
	labels = _of_unit(session.workplace, unit) if unit else None
	labels = _of_post(session.workplace) if labels is None else labels
	distinct = {
		(
			label.label_size,
			_own_printer(session.workplace, label),
			None if label.label_template else label.item_code,
		): label
		for label in labels
	}
	look = CACHED if frappe.flags.check_label_printers else KNOWN
	printers = [row for row in (_view(session.workplace, label, look) for label in distinct.values()) if row]
	waiting = [
		{"job": row.name, "name": row.reference_name, "printer": row.label_printer}
		for row in unconfirmed(session.workplace)
	]
	broken = [
		{
			"job": row.name,
			"name": row.reference_name,
			"printer": row.label_printer,
			"error": row.error_message,
		}
		for row in failed(session.workplace)
	]
	if not printers and not waiting and not broken:
		return {"printing": None}
	return {"printing": {"printers": printers, "waiting": waiting, "failed": broken}}


def _probe_all(addresses):
	if not addresses:
		return {}
	with ThreadPoolExecutor(max_workers=8) as pool:
		found = dict(zip((row.name for row in addresses), pool.map(_probe, addresses), strict=True))
	[_remember(name, online) for name, online in found.items()]
	return found


def _candidates(workplace, label_size):
	rows = frappe.get_all(
		"Label Printer",
		filters={"company": frappe.db.get_value("Workplace", workplace, "company"), "is_enabled": 1},
		fields=["name", "mock_printing", "ip_address", "port", "loaded_label_size"],
		order_by="name asc",
	)
	reasons = {
		row.name: next(
			(found["message"] for found in printer_resolution.printer_state_problems(row.name, label_size)),
			None if row.loaded_label_size else _("Printer {0}: no roll is marked").format(row.name),
		)
		for row in rows
	}
	online = _probe_all([row for row in rows if not reasons[row.name] and not row.mock_printing])
	places = _places([row.name for row in rows])
	return [
		{
			"printer": row.name,
			"place": places[row.name],
			"problem": reasons[row.name]
			or (None if online.get(row.name, True) else _("Printer {0} is not responding").format(row.name)),
		}
		for row in rows
	]


def _choices(workplace, label_size):
	rows = _candidates(workplace, label_size)
	return {
		"label_size": label_size,
		"suitable": [row for row in rows if not row["problem"]],
		"others": [row for row in rows if row["problem"]],
	}


@frappe.whitelist()
def choices(scanner: str, label_size: str):
	from erpnext.devices import scanner_session_api as api

	return _choices(api._assert_scanner_mine(scanner).workplace, label_size)


@frappe.whitelist()
def workplace_choices(workplace: str, label_size: str):
	frappe.only_for(("Manufacturing Manager", "System Manager"))
	return _choices(workplace, label_size)


def _fresh_session(row):
	from erpnext.devices import scanner_session_api as api

	fresh = api._read_session(api._scanner_row(row.name))
	api._publish_session_update(row.name, fresh)
	return fresh


def _post_labels(workplace, label_size):
	return [label for label in _of_post(workplace) if label.label_size == label_size]


def _end(workplace, label_size):
	for name in frappe.get_all(
		"Printer Substitution",
		filters={"workplace": workplace, "label_size": label_size, "ended_on": ("is", "not set")},
		pluck="name",
	):
		frappe.db.set_value("Printer Substitution", name, "ended_on", now_datetime())


def end_of_shift(shift, at):
	for name in frappe.get_all(
		"Printer Substitution",
		filters={"production_shift": shift, "ended_on": ("is", "not set")},
		pluck="name",
	):
		frappe.db.set_value("Printer Substitution", name, "ended_on", at)


def _switch(row, label_size, printer):
	from erpnext.manufacturing.flow import engine

	if not row.employee:
		frappe.throw(_("Scan your employee badge first"))
	labels = _post_labels(row.workplace, label_size)
	if not labels:
		frappe.throw(_("Workplace {0} prints no labels {1}").format(row.workplace, label_size))
	own = _own_printer(row.workplace, labels[0])
	_end(row.workplace, label_size)
	if not printer or printer == own:
		return
	company = frappe.db.get_value("Workplace", row.workplace, "company")
	found = frappe.db.get_value("Label Printer", printer, ["company", "loaded_label_size"], as_dict=True)
	if not found or found.company != company or found.loaded_label_size != label_size:
		frappe.throw(_("Printer {0} does not suit labels {1}").format(printer, label_size))
	check(printer, label_size)
	frappe.get_doc(
		{
			"doctype": "Printer Substitution",
			"workplace": row.workplace,
			"production_shift": engine.open_shift(row.employee, row.workplace),
			"employee": row.employee,
			"label_size": label_size,
			"own_printer": own,
			"label_printer": printer,
			"started_on": now_datetime(),
		}
	).insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def use_printer(scanner: str, label_size: str, printer: str | None = None):
	from erpnext.devices import scanner_session_api as api

	row = api._assert_scanner_mine(scanner)
	_switch(row, label_size, printer)
	return _fresh_session(row)


def _label_of_job(job):
	item_code = job.reference_doctype == "Serial No" and frappe.db.get_value(
		"Serial No", job.reference_name, "item_code"
	)
	own = item_label(item_code, job.workplace) if item_code else None
	return own if own and own.label_template == job.label_template else _label(job.label_template)


@frappe.whitelist(methods=["POST"])
def reprint(scanner: str, print_job: str):
	from erpnext.devices import scanner_session_api as api

	row = api._assert_scanner_mine(scanner)
	job = next(
		(job for job in [*failed(row.workplace), *unconfirmed(row.workplace)] if job.name == print_job), None
	)
	if not job:
		frappe.throw(_("Label {0} is not waiting on workplace {1}").format(print_job, row.workplace))
	label = _label_of_job(job)
	place = _place(row.workplace, label)
	trouble = _trouble(row.workplace, label, place.printer, FRESH)
	if trouble:
		frappe.throw(trouble)
	frappe.db.set_value(
		"Print Job",
		job.name,
		{
			"status": "Queued",
			"error_message": "",
			"label_printer": place.printer,
			"printer_substitution": place.substitution,
			**({"pcx_file": None} if place.printer != job.label_printer else {}),
		},
	)
	_enqueue(job.name)
	return _fresh_session(row)


def problems(route, bom):
	item = frappe.get_cached_value("BOM", bom, "item")
	marking = {
		row.branch_name
		for row in requirements.blank_branches(route)
		if requirements._blanks_of(route, row, bom)
	}
	operations = routes.bom_operations(bom)
	stages = [
		stage
		for stage in routes.route_doc(route).stages
		if stage.operation in operations or stage.branch in marking
	]
	return list(
		dict.fromkeys(
			_("{0}, workplace {1}: {2}").format(stage.stage_name, workplace, trouble)
			for stage in stages
			if actions.prints(route, stage.operation)
			for workplace in _posts_of(stage.operation)
			for label in _due(route, stage, [item], workplace)
			for trouble in [_trouble(workplace, label, _own_printer(workplace, label), SETTINGS)]
			if trouble
		)
	)


def _posts_of(operation):
	return frappe.get_all(
		"Workplace",
		filters=[["Workplace Operation", "operation", "=", operation], ["Workplace", "is_active", "=", 1]],
		pluck="name",
		order_by="name asc",
	)


def check_route(route, bom):
	found = problems(route, bom)
	if found:
		frappe.throw(_("Labels of the route will not print: {0}").format("; ".join(found)))
