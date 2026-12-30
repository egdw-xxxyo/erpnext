import hmac
import json
import textwrap
import time

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from erpnext.devices.script_references import load_refs

# ---------------------------------------------------------------------------
# Logger — injected into script event as e.logger
# ---------------------------------------------------------------------------


class ScriptLogger:
	def __init__(self):
		self._lines = []

	def _emit(self, level, args):
		parts = []
		for a in args:
			try:
				parts.append(a if isinstance(a, str) else json.dumps(a, default=str, ensure_ascii=False))
			except Exception:
				parts.append(str(a))
		ts = now_datetime().strftime("%H:%M:%S")
		self._lines.append(f"[{ts}] {level} {' '.join(parts)}")

	def log(self, *args):
		self._emit("LOG", args)

	def info(self, *args):
		self._emit("INFO", args)

	def warn(self, *args):
		self._emit("WARN", args)

	def warning(self, *args):
		self._emit("WARN", args)

	def error(self, *args):
		self._emit("ERROR", args)

	def debug(self, *args):
		self._emit("DEBUG", args)

	def render(self):
		return "\n".join(self._lines)


# ---------------------------------------------------------------------------
# State proxy — injected into script event as e.state
# ---------------------------------------------------------------------------


class ScannerStateProxy:
	def __init__(self, state_dict):
		self._current = state_dict or {}
		self._next = None
		self._cleared = False
		self._rev = self._current.get("rev")

	@property
	def name(self):
		return self._current.get("state")

	@property
	def context(self):
		return self._current.get("context", {})

	@property
	def subflow(self):
		return self._current.get("subflow")

	def set(self, state_name, context=None):
		next_state = {"state": state_name, "context": context or {}}
		sub = self.subflow
		if sub:
			next_state["subflow"] = sub
		self._next = next_state

	def update(self, patch, state_name=None):
		"""Merge `patch` into the context, keeping the rest of the frame.

		`set()` replaces the context wholesale; this is the additive counterpart for the
		common "remember one more thing" case. Staying in the current state is the default.
		"""
		next_state = {
			"state": state_name or self.name,
			"context": {**(self.context or {}), **(patch or {})},
		}
		sub = self.subflow
		if sub:
			next_state["subflow"] = sub
		self._next = next_state

	def set_subflow(self, subflow_name, state_name, context=None):
		self._next = {"subflow": subflow_name, "state": state_name, "context": context or {}}

	def exit_subflow(self, state_name=None, context=None):
		if state_name:
			self._next = {"state": state_name, "context": context or {}}
		else:
			self._cleared = True
			self._next = None

	def clear(self):
		self._cleared = True
		self._next = None

	def seed_defaults(self, root_script):
		"""Fill declared context defaults into the frame the script is about to read.

		Seeded on every scan, not only on a fresh frame: a script that resets its own context
		(CMD-RESET lands back on the first step) would otherwise lose the default and ask the
		operator for a value that never changes. A default also carries the session past the
		step it answers, so the scanner waits for the next scan the operator actually has to
		make.
		"""
		seeded = _seeded_frame(root_script, self._current)
		if seeded != self._current:
			self._current = seeded


# ---------------------------------------------------------------------------
# Scan event — wraps frappe._dict with helper methods
# ---------------------------------------------------------------------------


class ScanEvent(frappe._dict):
	def set_workplace(self, workplace_name):
		frappe.db.set_value("Scanner", self.scanner.name, "workplace", workplace_name)
		self.scanner.workplace = workplace_name

	def set_employee(self, employee_name):
		frappe.db.set_value("Scanner", self.scanner.name, "employee", employee_name)
		self.scanner.employee = employee_name


# ---------------------------------------------------------------------------
# Redis state helpers
# ---------------------------------------------------------------------------


def _state_key(scanner_name):
	return f"scanner_state:{scanner_name}"


def _last_active_key(scanner_name):
	return f"scanner_last_active:{scanner_name}"


def _touch_last_active(scanner_name):
	frappe.cache().set_value(_last_active_key(scanner_name), str(time.time()), expires_in_sec=86400 * 7)


def _load_state(scanner_name, timeout):
	raw = frappe.cache().get_value(_state_key(scanner_name))
	if not raw:
		return None
	state = json.loads(raw)
	if time.time() - state.get("updated_at", 0) > timeout:
		return _kept_frame(scanner_name, state)
	return state


KEPT_SECONDS = 86400 * 7


def _kept_frame(scanner_name, state):
	from erpnext.devices.scanner_session_api import _declared_context_fields

	workplace = frappe.db.get_value("Scanner", scanner_name, "workplace")
	if not workplace and not state.get("subflow"):
		return None
	script = _get_workplace_script(workplace) if workplace == state.get("workplace") else None
	held = _held_frame(script, workplace, state) if script and not state.get("subflow") else None
	if held:
		return held
	declared = _declared_context_fields(script.name, None) if script and not state.get("subflow") else {}
	kept = {
		key: value
		for key, value in (state.get("context") or {}).items()
		if value not in (None, "") and (declared.get(key) or {}).get("keep_on_timeout")
	}
	if not kept:
		_clear_state(scanner_name)
		return None
	return {"state": _subflow_initial_state(script.name), "context": kept, "rev": state.get("rev")}


def _held_frame(script, workplace, state):
	from erpnext.devices import builtin_flows

	builtin = builtin_flows.named(script.name)
	hold = builtin and builtin.get("hold_on_timeout")
	return {**state, "updated_at": time.time()} if hold and hold(workplace, state) else None


def _read_rev(scanner_name):
	raw = frappe.cache().get_value(_state_key(scanner_name))
	if not raw:
		return None
	try:
		return json.loads(raw).get("rev")
	except Exception:
		return None


def _save_state(scanner_name, state_dict, timeout):
	state_dict["updated_at"] = time.time()
	state_dict["rev"] = int(_read_rev(scanner_name) or 0) + 1
	state_dict["workplace"] = frappe.db.get_value("Scanner", scanner_name, "workplace")
	frappe.cache().set_value(
		_state_key(scanner_name),
		json.dumps(state_dict),
		expires_in_sec=max(timeout, KEPT_SECONDS),
	)


def _clear_state(scanner_name):
	frappe.cache().delete_value(_state_key(scanner_name))


# Known asymmetry, kept deliberately: a script that mutates `e.state.context` in place
# without calling set()/update() has its change persisted when no transition happened (we
# write `_current` below) and silently dropped when one did (we write `_next`). Scripts are
# expected to always go through set()/update(); changing the rule now would alter the
# behaviour of every existing script for no gain.
def _persist_state(scanner_name, state_proxy, timeout):
	stored_rev = _read_rev(scanner_name)
	if state_proxy._rev is not None and stored_rev != state_proxy._rev:
		# Someone (the mobile app) rewrote the frame while this scan was running. The
		# physical device is the source of truth, so the scan still wins — but say so.
		frappe.logger("scanner").warning(
			f"{scanner_name}: state frame changed under a running scan "
			f"(read rev {state_proxy._rev}, stored rev {stored_rev})"
		)
	if state_proxy._cleared:
		_clear_state(scanner_name)
		return
	if state_proxy._next:
		_save_state(scanner_name, state_proxy._next, timeout)
	elif state_proxy.name:
		_save_state(scanner_name, state_proxy._current, timeout)


# ---------------------------------------------------------------------------
# Subflow entries — simple per-state subflow switch (no stack)
# ---------------------------------------------------------------------------


def _load_subflow_entries(script_name):
	return frappe.get_all(
		"Workplace Script Subflow Entry",
		filters={"parent": script_name, "parenttype": "Workplace Script", "parentfield": "subflow_entries"},
		fields=["from_state", "trigger_type", "trigger_value", "target_subflow"],
		order_by="idx asc",
	)


def _match_subflow_entry(entries, scan_type, scan_ctx, current_state):
	cmd_doc = scan_ctx.get("doc") if scan_type == "command" else None
	for row in entries:
		if row.from_state != (current_state or ""):
			continue
		if row.trigger_type == "Command":
			if cmd_doc and getattr(cmd_doc, "barcode_id", None) == row.trigger_value:
				return row
		elif row.trigger_type == "Scan Type":
			if scan_type == row.trigger_value:
				return row
	return None


def _subflow_initial_state(subflow_name):
	from erpnext.devices import builtin_flows
	from erpnext.devices.doctype.workplace_script.workplace_script import (
		_resolve_default_snapshot,
	)

	builtin = builtin_flows.named(subflow_name)
	if builtin:
		return builtin_flows.initial_state(builtin)

	doc = frappe.get_cached_doc("Workplace Script", subflow_name)
	snap = _resolve_default_snapshot(doc)
	for s in snap.get("states", []) or []:
		if s.get("is_initial"):
			return s.get("state")
	return None


RESET_BARCODE_IDS = {"CMD-RESET", "CMD-RESET01"}


def _is_reset_scan(scan_type, scan_ctx):
	if scan_type != "command":
		return False
	doc = scan_ctx.get("doc")
	return bool(doc and getattr(doc, "barcode_id", None) in RESET_BARCODE_IDS)


def _seeded_frame(root_script, frame):
	"""`frame` with declared defaults filled in and the state moved past what they answer.

	Imported late for the same reason as `_publish_after_scan`: the session API imports this
	module. A script that declares no defaults gets `frame` back unchanged, exactly as before.
	"""
	from erpnext.devices.scanner_session_api import seeded_frame

	try:
		return seeded_frame(root_script, frame)
	except Exception:
		frappe.logger("scanner").warning(
			f"could not seed context defaults for {(frame or {}).get('subflow') or root_script}",
			exc_info=True,
		)
		return dict(frame or {})


def reset_frame(frame, root_script=None):
	"""Subflow-aware reset, shared by the CMD-RESET barcode and the mobile app.

	Inside a subflow, reset lands on that subflow's initial state and keeps the subflow;
	at root level — or when already sitting on that initial state — the frame is dropped
	entirely. Returns `(new_frame | None, display_message)`.
	"""
	cur_subflow = (frame or {}).get("subflow")
	if cur_subflow:
		sub_initial = _subflow_initial_state(cur_subflow)
		if sub_initial and (frame or {}).get("state") != sub_initial:
			reset = _seeded_frame(root_script, {"subflow": cur_subflow, "state": sub_initial, "context": {}})
			return reset, f"↺ {cur_subflow}\n{reset.get('state') or sub_initial}"
	return None, "↺ Скинуто"


def _handle_reset(state_proxy, root_script=None):
	frame, message = reset_frame(state_proxy._current, root_script)
	if frame:
		state_proxy._current = dict(frame)
		state_proxy._next = dict(frame)
		state_proxy._cleared = False
	else:
		state_proxy._cleared = True
		state_proxy._next = None
	return {"templateData": message}


def _enter_subflow(state_proxy, target_subflow, root_script=None):
	if not target_subflow:
		return None
	initial = _subflow_initial_state(target_subflow)
	if not initial:
		return {"templateData": f"Підпотік {target_subflow}\nне має початкового стану"}
	frame = _seeded_frame(root_script, {"subflow": target_subflow, "state": initial, "context": {}})
	state_proxy._current = dict(frame)
	state_proxy._next = dict(frame)
	state_proxy._cleared = False
	return None


def _active_subflow_after(state_proxy):
	if state_proxy._cleared:
		return None
	if state_proxy._next is not None:
		return state_proxy._next.get("subflow")
	return state_proxy.subflow


def _with_printer_warning(result, scanner, state_proxy, root_script, flow_before, logger):
	"""Append a printer warning when this scan opened a flow that prints and the bench cannot.

	Checked only when the active flow or the workplace changed, so the operator hears about a
	missing or dead printer at the moment they pick the flow — not after packing a whole box —
	and ordinary scans inside a flow pay nothing for it. Warns, never blocks: the flow may have
	steps that do not print, and the printer may be fixed before the label is due.
	"""
	from erpnext.devices.printer_resolution import script_printer_problems

	if scanner.workplace != flow_before[1]:
		root = _get_workplace_script(scanner.workplace)
		root_script = root.name if root else None
	script_after = _active_subflow_after(state_proxy) or root_script
	if (script_after, scanner.workplace) == flow_before or not script_after:
		return result

	problems = script_printer_problems(script_after, scanner.workplace, probe=True)
	if not problems:
		return result

	logger.warn(f"printer check {script_after}@{scanner.workplace}: {problems[0]['message']}")
	warning = "\n".join([_("⚠ Printer:"), problems[0]["short"]])
	result = dict(result)
	if result.get("templateData") is not None:
		result["templateData"] = f"{result['templateData']}\n{warning}"
	elif result.get("message") is not None:
		result["message"] = f"{result['message']}\n{warning}"
	return result


# ---------------------------------------------------------------------------
# Public endpoint
# ---------------------------------------------------------------------------


def _publish_after_scan(scanner, scan_log_row):
	"""Tell the operator's phone what just happened. Imported late: the session API imports
	this module, so a module-level import would be circular."""
	from erpnext.devices.scanner_session_api import publish_after_scan

	publish_after_scan(scanner, scan_log_row)


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def handle_scan(scanner_key: str | None = None, data: str | None = None):
	if not scanner_key or not parse_scan_data(data):
		frappe.response["http_status_code"] = 400
		return _resp(success=False, error="scanner_key and data are required")

	scanner = _authenticate(scanner_key)
	if not scanner:
		frappe.response["http_status_code"] = 403
		return _resp(success=False, error="Invalid or inactive scanner key")

	from erpnext.devices import scanner_relay

	target = scanner_relay.route(scanner, data)
	frappe.flags.relayed_from = scanner.name if target.name != scanner.name else None
	return fit_display(scanner, run_scan(target, data))


def _fit(text, cols, rows):
	lines = [
		part
		for line in str(text).split("\n")
		for part in (textwrap.wrap(line, cols, break_on_hyphens=False) or [""])
	]
	return "\n".join(lines[:rows])


def fit_display(scanner, result):
	if scanner.is_virtual or not isinstance(result, dict):
		return result
	config = scanner.get_configuration()
	cols = cint(config.get("display_chars_per_row")) or 20
	rows = cint(config.get("display_rows")) or 10
	return {
		**result,
		**{key: _fit(result[key], cols, rows) for key in ("message", "error") if result.get(key)},
	}


MULTIPLE_SCAN_TYPE = "multiple"


def parse_scan_data(data):
	"""The codes in one scan request, as a list of non-empty strings.

	`data` is one code (what every device sends) or several at once: a list from a JSON body,
	or a JSON array in a query string (`data=["A","B"]`). Text that only looks like an array
	but is not a list of plain values stays one code, so no real barcode is ever split.
	"""
	if isinstance(data, str) and data.strip().startswith("["):
		try:
			parsed = json.loads(data)
		except ValueError:
			parsed = None
		if isinstance(parsed, list) and all(isinstance(c, str | int | float) for c in parsed):
			data = parsed

	if isinstance(data, list | tuple):
		return [str(c).strip() for c in data if c is not None and str(c).strip()]

	text = str(data or "").strip()
	return [text] if text else []


def _resolved_scan(data):
	scan_type, scan_ctx = _resolve_scan(data)
	return frappe._dict(
		{
			"data": data,
			"scan_type": scan_type,
			"doc": scan_ctx.get("doc"),
			"item_code": scan_ctx.get("item_code"),
			"barcode": scan_ctx.get("barcode"),
		}
	)


def run_scan(scanner, data):
	session = frappe.local.session
	saved = {key: session.get(key) for key in ("user", "sid", "data")}
	try:
		return _run_scan(scanner, data)
	finally:
		frappe.set_user(saved["user"])  # nosemgrep: frappe-semgrep-rules.rules.security.frappe-setuser
		session.update(saved)


def _run_scan(scanner, data):
	"""Everything a scan does, once the device behind it is known.

	Split out of `handle_scan` so the session API can press a command button on the
	operator's behalf: a button is the same barcode, and it must go through the same script,
	the same state frame and the same scan log — otherwise the two ways of running a flow
	would start to disagree.

	Several codes in one request (`parse_scan_data`) are one scan, not a loop: the script runs
	once with `e.scan_type == "multiple"`, `e.data` the list of codes and `e.scans` each code
	resolved on its own, so it can act on all of them together. A single code behaves exactly
	as before; `e.scans` then holds just that code, so a script may iterate either way.
	"""
	t_start = time.perf_counter()

	_touch_last_active(scanner.name)
	codes = parse_scan_data(data)
	data = codes[0] if len(codes) == 1 else "\n".join(codes)

	state_timeout = scanner.get_state_timeout()
	state_dict = _load_state(scanner.name, state_timeout)
	state_proxy = ScannerStateProxy(state_dict)
	logger = ScriptLogger()

	t_resolve_start = time.perf_counter()
	scans = [_resolved_scan(code) for code in codes]
	if len(scans) == 1:
		scan = scans[0]
		scan_type = scan.scan_type
		scan_ctx = {"doc": scan.doc, "item_code": scan.item_code, "barcode": scan.barcode}
	else:
		scan_type, scan_ctx = MULTIPLE_SCAN_TYPE, {}
	resolve_ms = int((time.perf_counter() - t_resolve_start) * 1000)

	workplace_doc = frappe.get_doc("Workplace", scanner.workplace) if scanner.workplace else None

	event = ScanEvent(
		{
			"data": data if len(codes) == 1 else codes,
			"scans": scans,
			"scan_type": scan_type,
			"doc": scan_ctx.get("doc"),
			"item_code": scan_ctx.get("item_code"),
			"barcode": scan_ctx.get("barcode"),
			"scanner": scanner,
			"workplace": workplace_doc,
			"employee": scanner.employee,
			"state": state_proxy,
			"logger": logger,
		}
	)

	workplace_script = _get_workplace_script(scanner.workplace)
	if not workplace_script:
		frappe.db.commit()
		return _resp(success=False, error="No Workplace Script configured")

	state_proxy.seed_defaults(workplace_script.name)
	flow_before = (state_proxy.subflow or workplace_script.name, scanner.workplace)

	_impersonate(scanner.employee)

	scan_log_row = _create_scan_log(scanner, data, state_proxy.name)
	frappe.flags.scan_log_entry = scan_log_row
	frappe.flags.scan_scanner = scanner.name

	try:
		from erpnext.devices.doctype.device_script.device_script import (
			get_active_scripts,
		)

		scanner_scripts = get_active_scripts("Scanner")
		scripts_ns = _build_scripts_namespace(scanner_scripts)

		t_script_start = time.perf_counter()

		if _is_reset_scan(scan_type, scan_ctx):
			result = _handle_reset(state_proxy, workplace_script.name)
		else:
			active_script_name = state_proxy.subflow or workplace_script.name
			current_state = state_proxy.name or _subflow_initial_state(active_script_name)
			entry = _match_subflow_entry(
				_load_subflow_entries(active_script_name),
				scan_type,
				scan_ctx,
				current_state,
			)
			if entry:
				err = _enter_subflow(state_proxy, entry.target_subflow, workplace_script.name)
				result = err if err else _execute_workplace_script(workplace_script, event, scripts_ns)
			else:
				result = _execute_workplace_script(workplace_script, event, scripts_ns)

		script_ms = int((time.perf_counter() - t_script_start) * 1000)

		_persist_state(scanner.name, state_proxy, state_timeout)

		if result:
			result = _with_printer_warning(
				result, scanner, state_proxy, workplace_script.name, flow_before, logger
			)
			message = result.get("message")
			if result.get("templateData") is not None:
				message = _apply_message_template(scanner, data, result.get("templateData"))

			total_ms = int((time.perf_counter() - t_start) * 1000)
			_update_scan_log(
				scanner,
				scan_log_row,
				status="Success",
				target_doctype=result.get("target_doctype"),
				target_document=result.get("target_document"),
				result_message=message,
				prompt=result.get("prompt"),
				resolve_ms=resolve_ms,
				script_ms=script_ms,
				total_ms=total_ms,
				script_logs=logger.render() or None,
			)
			frappe.db.commit()
			_publish_after_scan(scanner, scan_log_row)
			return _resp(
				success=True,
				message=message,
				prompt=result.get("prompt"),
				image=result.get("image"),
				workplace=scanner.workplace,
				employee=scanner.employee,
				state=state_proxy._next.get("state")
				if state_proxy._next
				else state_proxy.name
				if not state_proxy._cleared
				else None,
				scan_log=scan_log_row,
			)

		total_ms = int((time.perf_counter() - t_start) * 1000)
		_update_scan_log(
			scanner,
			scan_log_row,
			status="Error",
			error_message="on_scan handler not found or returned None",
			resolve_ms=resolve_ms,
			script_ms=script_ms,
			total_ms=total_ms,
			script_logs=logger.render() or None,
		)
		frappe.db.commit()
		_publish_after_scan(scanner, scan_log_row)
		return _resp(success=False, error="on_scan handler not found or returned None", scan_log=scan_log_row)

	except Exception as e:
		_persist_state(scanner.name, state_proxy, state_timeout)
		total_ms = int((time.perf_counter() - t_start) * 1000)
		_update_scan_log(
			scanner,
			scan_log_row,
			status="Error",
			error_message=str(e),
			resolve_ms=resolve_ms,
			total_ms=total_ms,
			script_logs=logger.render() or None,
		)
		frappe.db.commit()
		_publish_after_scan(scanner, scan_log_row)
		return _resp(success=False, error=frappe.utils.strip_html_tags(str(e)), scan_log=scan_log_row)


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


def _authenticate(scanner_key):
	from erpnext.devices.doctype.scanner.scanner import compute_auth_token

	for row in frappe.get_all("Scanner", filters={"is_active": 1}, fields=["name", "api_key"]):
		if row.api_key and hmac.compare_digest(compute_auth_token(row.api_key), scanner_key):
			return frappe.get_doc("Scanner", row.name)
	return None


def _get_workplace_script(workplace):
	from erpnext.devices import builtin_flows
	from erpnext.devices.doctype.workplace_script.workplace_script import script_for_workplace

	name = script_for_workplace(workplace)
	if not name:
		return None
	builtin = builtin_flows.named(name)
	if builtin:
		return builtin_flows.script_row(builtin)
	return frappe.db.get_value("Workplace Script", name, ["name", "script", "otdr_session"], as_dict=True)


def _impersonate(employee_name):
	if employee_name:
		user_id = frappe.db.get_value("Employee", employee_name, "user_id")
		if user_id:
			frappe.set_user(user_id)
			return
	frappe.set_user("Administrator")


# ---------------------------------------------------------------------------
# Scan log (child table on Scanner doc)
# ---------------------------------------------------------------------------


def _create_scan_log(scanner, data, scanner_state=None):
	row_name = scanner.add_scan_log(
		timestamp=now_datetime(),
		raw_data=data,
		status="Processing",
		scanner_state=scanner_state,
		relayed_from=frappe.flags.relayed_from,
	)
	frappe.db.commit()
	return row_name


def _update_scan_log(scanner, row_name, **kwargs):
	updates = {}
	for key in (
		"status",
		"resolved_action",
		"scanner_mode",
		"scanner_state",
		"target_doctype",
		"target_document",
		"result_message",
		"prompt",
		"error_message",
		"resolve_ms",
		"script_ms",
		"total_ms",
		"script_logs",
	):
		if key in kwargs and kwargs[key] is not None:
			updates[key] = kwargs[key]
	if updates:
		scanner.update_scan_log(row_name, **updates)


# ---------------------------------------------------------------------------
# Resolution: what was scanned?
# ---------------------------------------------------------------------------


def _resolve_scan(data):
	wp = frappe.db.get_value("Workplace", {"barcode": data, "is_active": 1}, "name")
	if wp:
		return "workplace", {"doc": frappe.get_doc("Workplace", wp)}

	emp = frappe.db.get_value("Employee", {"attendance_device_id": data}, "name")
	if emp:
		return "employee", {"doc": frappe.get_doc("Employee", emp)}

	if frappe.db.exists("Job Card", data):
		return "job_card", {"doc": frappe.get_doc("Job Card", data)}

	if frappe.db.exists("Serial No", data):
		doc = frappe.get_doc("Serial No", data)
		return "serial_no", {"doc": doc, "item_code": doc.item_code}

	cmd = frappe.db.get_value("Scanner Command", {"barcode_id": data}, "name")
	if cmd:
		return "command", {"doc": frappe.get_doc("Scanner Command", cmd)}

	pkg_tmpl = frappe.db.get_value("Packing Template", {"barcode_id": data, "is_active": 1}, "name")
	if pkg_tmpl:
		return "packing_template", {"doc": frappe.get_doc("Packing Template", pkg_tmpl)}

	item_barcode = frappe.db.get_value("Item Barcode", {"barcode": data}, "parent")
	if item_barcode:
		return "item", {
			"doc": frappe.get_doc("Item", item_barcode),
			"item_code": item_barcode,
			"barcode": data,
		}

	if frappe.db.exists("Item", data):
		return "item", {"doc": frappe.get_doc("Item", data), "item_code": data}

	hooked = next(
		(
			part
			for part in (frappe.get_attr(path)(data) for path in frappe.get_hooks("scan_resolvers"))
			if part
		),
		None,
	)
	if hooked:
		return hooked

	return "unknown", {}


# ---------------------------------------------------------------------------
# Script execution
# ---------------------------------------------------------------------------


def _build_scripts_namespace(scanner_scripts):
	scripts = frappe._dict()
	for ss in scanner_scripts:
		ns = {
			"frappe": frappe,
			"json": json,
			"refs": load_refs("Device Script", ss.get("name") or ss.script_name),
		}
		exec(ss.script, ns)
		key = ss.script_name.lower().replace(" ", "_").replace("-", "_")
		scripts[key] = frappe._dict(ns)
	return scripts


def _execute_workplace_script(workplace_script, event, scripts):
	from erpnext.devices import builtin_flows
	from erpnext.devices.doctype.workplace_script.workplace_script import (
		_resolve_default_snapshot,
	)

	builtin = builtin_flows.named(workplace_script.name)
	if builtin:
		return builtin_flows.run(builtin, "on_scan", event)

	ws_snap = _resolve_default_snapshot(workplace_script)
	ws_ns = {
		"frappe": frappe,
		"json": json,
		"scripts": scripts,
		"refs": load_refs("Workplace Script", workplace_script.name),
		"script_name": workplace_script.name,
	}
	exec(ws_snap.get("script", "") or "", ws_ns)

	handler = ws_ns.get("on_scan")
	if not handler:
		return None
	return handler(event)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _apply_message_template(scanner, scanned_data, template_data):
	config = scanner.get_configuration()
	template = config.get("message_template") or ""
	if not template:
		return template_data or ""

	employee_name = ""
	if scanner.employee:
		emp = frappe.db.get_value("Employee", scanner.employee, ["shortname", "employee_name"], as_dict=True)
		if emp:
			employee_name = emp.shortname or emp.employee_name or scanner.employee
		else:
			employee_name = scanner.employee

	header = template.replace("{employee_name}", employee_name or "-")
	header = header.replace("{workplace}", scanner.workplace or "-")
	header = header.replace("{scanned_data}", scanned_data or "-")
	header = header.replace("\\n", "\n")

	if template_data:
		return header + template_data
	return header


def _resp(success=True, **kwargs):
	result = {"success": success}
	for key in (
		"action",
		"message",
		"error",
		"prompt",
		"mode",
		"scan_log",
		"target_doctype",
		"target_document",
		"workplace",
		"employee",
		"image",
		"state",
	):
		if key in kwargs:
			result[key] = kwargs[key]
	return result


# ---------------------------------------------------------------------------
# Scheduled job — runs every 5 minutes
# ---------------------------------------------------------------------------


def _holds_stage(row):
	raw = frappe.cache().get_value(_state_key(row.name))
	state = json.loads(raw) if raw else None
	if not state or not row.workplace or state.get("subflow") or state.get("workplace") != row.workplace:
		return False
	script = _get_workplace_script(row.workplace)
	return bool(script and _held_frame(script, row.workplace, state))


def expire_scanner_sessions():
	from erpnext.devices import scanner_relay

	now = time.time()
	scanners = frappe.get_all(
		"Scanner",
		filters={"is_active": 1},
		fields=["name", "scanner_configuration", "employee", "workplace", "fixed_workplace"],
	)

	for row in scanners:
		scanner_name = row.name
		if row.scanner_configuration:
			config = frappe.get_cached_doc("Scanner Configuration", row.scanner_configuration)
			idle_timeout = config.get("idle_timeout") or 3600
			state_timeout = config.get("state_timeout") or 300
		else:
			idle_timeout = 3600
			state_timeout = 300

		last_active_raw = frappe.cache().get_value(_last_active_key(scanner_name))
		last_active = float(last_active_raw) if last_active_raw else None

		if last_active is not None and (now - last_active) > idle_timeout and not _holds_stage(row):
			if row.employee or (row.workplace and not row.fixed_workplace):
				frappe.db.set_value(
					"Scanner",
					scanner_name,
					{"employee": None, "relay_to": None}
					if row.fixed_workplace
					else {"employee": None, "workplace": None},
				)
				scanner_relay.detach(scanner_name)
				frappe.logger().info(
					f"Scanner session expired: {scanner_name} (idle {int(now - last_active)}s > {idle_timeout}s)"
				)

		state_raw = frappe.cache().get_value(_state_key(scanner_name))
		if state_raw:
			state = json.loads(state_raw)
			updated_at = state.get("updated_at", 0)
			if (now - updated_at) > state_timeout:
				_kept_frame(scanner_name, state)

	frappe.db.commit()
