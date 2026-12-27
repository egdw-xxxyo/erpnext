import warnings
from contextlib import contextmanager
from functools import reduce

import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import engine, labels

SCAN = "Scan"
FIELD = "Field"
OTDR = "OTDR"
NEW_UNIT = "New Unit"
TICK = "Tick"
PRINTER = "Printer"
ACTIONS = (SCAN, FIELD, OTDR, NEW_UNIT, TICK, PRINTER)
UNIT_PLACEHOLDER = "{unit}"
DOCUMENTS = (
	"Stock Entry",
	"Purchase Receipt",
	"Quality Inspection",
	"Disposal Act",
	"Warehouse Count",
	"Print Job",
)


def _json_safe(value):
	return frappe.parse_json(frappe.as_json(value))


@contextmanager
def _sandbox():
	db = frappe.db
	db._disable_transaction_control += 1
	frappe.flags.flow_trace = []
	frappe.flags.flow_simulation_started = db.sql("select now(6)")[0][0]
	try:
		with warnings.catch_warnings():
			warnings.simplefilter("ignore")
			yield
	finally:
		frappe.flags.flow_trace = None
		frappe.flags.flow_simulation_started = None
		db._disable_transaction_control -= 1
		db.rollback()


def _employee(employee):
	found = employee or frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
	if not found:
		frappe.throw(_("Choose the employee who runs the scenario"))
	return found


def _scanner(run, post):
	if not frappe.db.get_value("Workplace", post, "is_active"):
		frappe.throw(_("Workplace {0} is disabled: the post does nothing until it is enabled").format(post))
	if post not in run.scanners or not frappe.db.exists("Scanner", run.scanners[post]):
		run.post = None
		run.scanners[post] = (
			frappe.get_doc(
				{
					"doctype": "Scanner",
					"scanner_name": f"SIM {frappe.generate_hash(length=8)}",
					"is_virtual": 1,
					"is_active": 1,
					"workplace": post,
					"employee": run.employee,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	if run.post != post:
		engine.open_shift(run.employee, post)
		run.post = post
	return run.scanners[post]


def _code(run, code):
	code = "" if code is None else str(code)
	if UNIT_PLACEHOLDER in code and not run.unit:
		frappe.throw(_("The run has no unit yet: first mark a blank, scan a unit or add a new unit"))
	return code.replace(UNIT_PLACEHOLDER, run.unit or "")


def _scan(run, step):
	from erpnext.devices.scanner_session_api import send_scan

	reply = send_scan(_scanner(run, step.post), _code(run, step.code))
	result = reply.get("result") or {}
	target = (
		frappe.db.get_value(
			"Scanner Scan Log Entry", result["scan_log"], ["target_doctype", "target_document"], as_dict=True
		)
		if result.get("scan_log")
		else None
	)
	return {**reply, "result": {**result, **(target or {})}}


def _field(run, step):
	from erpnext.devices.scanner_session_api import set_context_field

	return {
		"result": {"success": True},
		"session": set_context_field(_scanner(run, step.post), step.field_key, _code(run, step.value)),
	}


def _otdr(run, step):
	from erpnext.devices.otdr_simulator import simulate_measurement
	from erpnext.devices.scanner_session_api import _read_session, _scanner_row

	scanner = _scanner(run, step.post)
	found = simulate_measurement(
		scanner, _code(run, step.code) or run.unit, step.value, step.distance or None
	)
	return {
		"result": {
			"success": found.get("success") is not False and found.get("verdict") != "Fail",
			"message": " ".join(part for part in [found.get("verdict"), found.get("reason")] if part),
			"error": found.get("error"),
		},
		"session": _read_session(_scanner_row(scanner)),
	}


def _new_unit(run, step):
	name = labels.new_free_unit(step.value or None)
	return {"result": {"success": True, "message": _("New unit {0}").format(name), "target_document": name}}


def _tick(run, step):
	from erpnext.manufacturing.flow.checklist import tick_step

	done = cint(step.value if step.value not in (None, "") else 1)
	session = tick_step(_scanner(run, step.post), step.code, done)
	text = next(
		(
			row.get("text")
			for row in (session.get("checklist") or {}).get("steps") or []
			if row.get("id") == step.code
		),
		step.note or step.code,
	)
	return {
		"result": {
			"success": True,
			"message": (_("Ticked: {0}") if done else _("Unticked: {0}")).format(text),
		},
		"session": session,
	}


def _printer(run, step):
	from erpnext.manufacturing.flow.printing import use_printer

	return {
		"result": {
			"success": True,
			"message": _("Labels are printed on: {0}").format(step.value)
			if step.value
			else _("Labels are printed on the printer of the workplace"),
		},
		"session": use_printer(_scanner(run, step.post), step.field_key, step.value or None),
	}


HANDLERS = {SCAN: _scan, FIELD: _field, OTDR: _otdr, NEW_UNIT: _new_unit, TICK: _tick, PRINTER: _printer}


def _documents():
	return {
		doctype: set(
			frappe.get_all(
				doctype, filters={"creation": (">=", frappe.flags.flow_simulation_started)}, pluck="name"
			)
		)
		for doctype in DOCUMENTS
	}


def _document_rows(doctype, names):
	return [
		{
			"doctype": doctype,
			"name": doc.name,
			"docstatus": doc.docstatus,
			"purpose": doc.get("purpose")
			or doc.get("inspection_type")
			or doc.get("supplier")
			or doc.get("label_template"),
			"items": [
				{
					"item_code": row.get("item_code"),
					"qty": flt(row.get("qty")),
					"batch_no": row.get("batch_no"),
					"serial_no": row.get("serial_no"),
					"from": row.get("s_warehouse"),
					"to": row.get("t_warehouse") or row.get("warehouse"),
				}
				for row in doc.get("items") or []
			],
			"status": doc.get("status"),
		}
		for doc in (frappe.get_doc(doctype, name) for name in sorted(names))
	]


def _new_documents(before):
	after = _documents()
	return [row for doctype in DOCUMENTS for row in _document_rows(doctype, after[doctype] - before[doctype])]


def _unit_of(reply, session):
	result = reply.get("result") or {}
	field = next(
		(f.get("value") for f in (session or {}).get("context_fields") or [] if f.get("key") == "unit"), None
	)
	target = (
		result.get("target_document")
		if result.get("target_doctype", "Production Unit") == "Production Unit"
		else None
	)
	return field or target


def _unit(name):
	if not name or not frappe.db.exists("Production Unit", name):
		return None
	doc = frappe.get_doc("Production Unit", name)
	return {
		"name": doc.name,
		"status": doc.status,
		"next_stage": doc.next_stage,
		"current_operation": doc.current_operation,
		"serial_no": doc.serial_no,
		"base_item": doc.base_item,
		"stages": [
			{
				"stage_no": row.stage_no,
				"stage_name": row.stage_name,
				"result": row.result,
				"reason": row.reason,
				"done": bool(row.finished_on),
			}
			for row in doc.stages
		],
		"components": [
			{
				"stage_no": row.stage_no,
				"item_code": row.item_code,
				"qty": flt(row.qty),
				"batch_no": row.batch_no,
				"serial_no": row.serial_no,
				"warehouse": row.warehouse,
			}
			for row in doc.components
		],
	}


def _session_view(session):
	return {
		"state": session.get("state"),
		"state_label": session.get("state_label"),
		"script": session.get("script"),
		"commands": [{"command": c["command"], "label": c["label"]} for c in session.get("commands") or []],
		"fields": [
			{"key": f["key"], "label": f["label"], "value": f.get("display") or f.get("value")}
			for f in session.get("context_fields") or []
			if f.get("value") not in (None, "") and not f.get("undeclared")
		],
	}


def _run_step(run, step):
	point = f"flow_sim_step_{step.idx}"
	frappe.db.savepoint(point)
	before = _documents()
	trace_from = len(frappe.flags.flow_trace)
	frappe.local.message_log = []
	try:
		reply = HANDLERS[step.action](run, step)
	except Exception as error:
		frappe.db.rollback(save_point=point)
		reply = {
			"result": {
				"success": False,
				"error": frappe.utils.strip_html_tags(str(error) or type(error).__name__),
			}
		}
	frappe.local.message_log = []
	session = reply.get("session") or {}
	run.unit = _unit_of(reply, session) or run.unit
	result = reply.get("result") or {}
	return _json_safe(
		{
			"idx": step.idx,
			"action": step.action,
			"post": step.post,
			"code": str(step.code or "").replace(UNIT_PLACEHOLDER, run.unit or UNIT_PLACEHOLDER),
			"success": result.get("success") is not False,
			"message": result.get("message"),
			"error": result.get("error"),
			"prompt": result.get("prompt"),
			"session": _session_view(session) if session else None,
			"hooks": frappe.flags.flow_trace[trace_from:],
			"unit": _unit(run.unit),
			"documents": _new_documents(before),
		}
	)


def _steps(rows):
	return [
		frappe._dict({**row, "idx": cint(row.get("idx")) or position, "action": row.get("action") or SCAN})
		for position, row in enumerate((frappe._dict(value) for value in rows), start=1)
	]


def _check(steps):
	unknown = [step for step in steps if step.action not in ACTIONS]
	if unknown:
		frappe.throw(_("Unknown scenario action: {0}").format(unknown[0].action))
	missing = [step for step in steps if step.action != NEW_UNIT and not step.post]
	if missing:
		frappe.throw(_("Step {0}: choose the workplace").format(missing[0].idx))


def _tablet(run, post):
	from erpnext.devices.scanner_session_api import get_scanner_session

	if not post:
		return None
	frappe.local.message_log = []
	try:
		return _json_safe({**get_scanner_session(_scanner(run, post)), "unit_card": _unit(run.unit)})
	except Exception as error:
		return {"error": frappe.utils.strip_html_tags(str(error) or type(error).__name__), "workplace": post}
	finally:
		frappe.local.message_log = []


def _simulate(steps, employee=None, post=None):
	frappe.only_for(("Manufacturing Manager", "System Manager"))
	steps = _steps(steps)
	_check(steps)
	run = frappe._dict(employee=_employee(employee), scanners={}, post=None, unit=None)
	with _sandbox():
		results = [_run_step(run, step) for step in steps]
		tablet = _tablet(run, post)
	[_forget_scanner(value) for value in run.scanners.values()]
	return results, tablet


def simulate(steps, employee=None):
	return _simulate(steps, employee)[0]


def _forget_scanner(name):
	from erpnext.devices.doctype.scanner.scanner_api import _last_active_key, _state_key

	frappe.cache().delete_value(_state_key(name))
	frappe.cache().delete_value(_last_active_key(name))


@frappe.whitelist(methods=["POST"])
def run_steps(steps: str | list, employee: str | None = None):
	return simulate(frappe.parse_json(steps) or [], employee)


@frappe.whitelist(methods=["POST"])
def play(steps: str | list, employee: str | None = None, post: str | None = None):
	results, tablet = _simulate(frappe.parse_json(steps) or [], employee, post)
	return {"results": results, "tablet": tablet}


@frappe.whitelist(methods=["POST"])
def run_scenario(scenario: str):
	doc = frappe.get_doc("Flow Scenario", scenario)
	doc.check_permission("read")
	return simulate([row.as_dict() for row in doc.steps], doc.employee)


def _route_posts(route):
	order = {stage.operation: stage for stage in route.stages}
	rows = frappe.get_all(
		"Workplace Operation",
		filters={"parenttype": "Workplace", "operation": ("in", list(order) or [""])},
		fields=["parent", "operation"],
	)
	posts = sorted(
		{row.parent for row in rows},
		key=lambda post: min(order[r.operation].idx for r in rows if r.parent == post),
	)
	served = {
		post: [
			order[r.operation]
			for r in sorted((r for r in rows if r.parent == post), key=lambda r: order[r.operation].idx)
		]
		for post in posts
	}
	return [
		{
			"post": post,
			"disabled": not frappe.db.get_value("Workplace", post, "is_active"),
			"stages": [f"{stage.idx}. {stage.stage_name}" for stage in served[post]],
			"stage_names": [stage.stage_name for stage in served[post]],
			"first_stage": served[post][0].idx,
			"branch": served[post][0].branch or "",
			"workstation": any(stage.needs_workstation for stage in served[post]),
			"device": any(stage.inspection == "Device" for stage in served[post]),
		}
		for post in posts
	]


def _parts(route):
	from erpnext.manufacturing.flow import requirements, routes

	bom = next(iter(routes.route_boms(route.name)), None) or next((row.bom for row in route.boms), None)
	layout = requirements.layout(route.name, requirements.bom_items(bom)) if bom else []
	return [
		{
			"item_code": row.item_code,
			"stage_no": row.stage_no,
			"qty": row.qty,
			"codes": _codes(row),
		}
		for row in layout
		if row.scan
	]


def _codes(row):
	if row.has_serial_no:
		return frappe.get_all(
			"Serial No",
			filters={"item_code": row.item_code, "status": "Active", "warehouse": ("is", "set")},
			pluck="name",
			limit=8,
		)
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	held = reduce(
		lambda acc, r: {**acc, r.batch_no: acc.get(r.batch_no, 0) + flt(r.qty)},
		(
			r
			for r in (frappe._dict(value) for value in get_batch_qty(item_code=row.item_code) or [])
			if flt(r.qty) > 0
		),
		{},
	)
	return [name for name, _qty in sorted(held.items(), key=lambda pair: -pair[1])][:8]


def _command_labels():
	from erpnext.manufacturing.flow import post_flow
	from erpnext.manufacturing.flow import scanner as flow_scanner

	return [
		{"code": code, "label": _(flow_scanner.COMMANDS[code][0])}
		for code in dict.fromkeys(command for _source, command, *_rest in post_flow.COMMANDS)
		if code in flow_scanner.COMMANDS
	] + [
		{"code": row.barcode_id, "label": row.name}
		for row in frappe.get_all("Scanner Command", fields=["name", "barcode_id"], order_by="name")
		if row.barcode_id
	]


def _common_palette():
	return {
		"workplaces": frappe.get_all("Workplace", filters={"is_active": 1}, pluck="name", order_by="name"),
		"commands": list({row["code"]: row for row in _command_labels()}.values()),
		"workstations": [
			{"code": row.barcode or row.name, "label": row.name}
			for row in frappe.get_all(
				"Workstation", filters={"disabled": 0}, fields=["name", "barcode"], order_by="name"
			)
		],
		"employee": frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name"),
	}


def _due_post(route, stage, posts):
	serving = [row for row in posts if stage and f"{stage.idx}. {stage.stage_name}" in row["stages"]]
	return next((row["post"] for row in serving if not row["disabled"]), None) or (
		serving[0]["post"] if serving else None
	)


def _units_in_work(route, posts):
	from erpnext.manufacturing.flow import engine, routes

	units = frappe.get_all(
		"Production Unit",
		filters={"route": route.name, "status": "In Work"},
		pluck="name",
		order_by="creation desc",
		limit=50,
	)
	return [
		{
			"unit": unit.name,
			"work_order": unit.work_order,
			"stage": f"{stage.idx}. {stage.stage_name}" if stage else "",
			"started": bool(row),
			"post": _due_post(route, stage, posts),
		}
		for unit in (frappe.get_doc("Production Unit", name) for name in units)
		for row in [engine.open_row(unit)]
		for number in [row.stage_no if row else unit.next_stage]
		for stage in [routes.stage(unit.route, number) if 0 < (number or 0) <= len(route.stages) else None]
		if stage
	]


def _route_palette(route):
	from erpnext.manufacturing.flow import post_flow, routes

	doc = routes.route_doc(route)
	posts = _route_posts(doc)
	return {
		"kind": "route",
		"title": doc.get("route_name") or doc.name,
		"posts": posts,
		"units": _units_in_work(doc, posts),
		"parts": _parts(doc),
		"fields": [{"key": row["key"], "label": _(row["label"])} for row in post_flow.CONTEXT_FIELDS],
		"work_orders": frappe.get_all(
			"Work Order",
			filters={
				"docstatus": 1,
				"status": ("in", ("Not Started", "In Process")),
				"bom_no": ("in", routes.route_boms(route) or [""]),
			},
			fields=["name", "production_item"],
			order_by="creation desc",
			limit=20,
		),
	}


def _flow_items(flow):
	from erpnext.stock.warehouse_flow import _group_items

	named = [row.item_code for row in flow.items]
	return list(
		dict.fromkeys([*named, *(sorted(_group_items(flow.item_group))[:30] if flow.item_group else [])])
	)


def _flow_palette(name):
	from erpnext.stock import warehouse_flow

	flow = frappe.get_doc("Warehouse Flow", name)
	items = [
		frappe._dict(row)
		for row in frappe.get_all(
			"Item",
			filters={"name": ("in", _flow_items(flow) or [""])},
			fields=["name as item_code", "has_serial_no", "has_batch_no"],
		)
	]
	return {
		"kind": "flow",
		"title": flow.flow_name or flow.name,
		"posts": [
			{"post": post, "stages": [_("Warehouse flow")]}
			for post in frappe.get_all(
				"Workplace", filters={"warehouse_flow": name}, pluck="name", order_by="name"
			)
		],
		"parts": [
			{"item_code": row.item_code, "stage_no": None, "qty": 1, "codes": _codes(row)}
			for row in items
			if row.has_serial_no or row.has_batch_no
		],
		"items": [row.item_code for row in items],
		"fields": [{"key": row["key"], "label": _(row["label"])} for row in warehouse_flow.CONTEXT_FIELDS],
		"work_orders": [],
	}


@frappe.whitelist()
def palette(route: str | None = None, flow: str | None = None):
	if flow:
		frappe.has_permission("Warehouse Flow", "read", throw=True)
		return {**_common_palette(), **_flow_palette(flow)}
	frappe.has_permission("Process Route", "read", throw=True)
	return {**_common_palette(), **_route_palette(route)}
