import json

import frappe
from frappe import _
from frappe.model.document import Document

from erpnext.devices.script_references import load_refs, validate_refs


class StateMachineError(Exception):
	pass


class TransitionError(Exception):
	pass


class _GuardedStateProxy:
	"""Wraps the real ScannerStateProxy to enforce declared transitions.

	`e.state.set(target, ctx)` is allowed only if (current_state, target) is in the
	Transitions table — or if target == current_state (self-transition is always allowed,
	used to update context). `e.state.clear()` is always allowed (reset to initial).
	"""

	__slots__ = ("_real", "_current", "_allowed")

	def __init__(self, real, current_state, allowed_targets):
		object.__setattr__(self, "_real", real)
		object.__setattr__(self, "_current", current_state)
		object.__setattr__(self, "_allowed", allowed_targets)

	@property
	def name(self):
		return self._real.name

	@property
	def context(self):
		return self._real.context

	@property
	def subflow(self):
		return getattr(self._real, "subflow", None)

	def set(self, state_name, context=None):
		if state_name != self._current and state_name not in self._allowed:
			raise TransitionError(f"{self._current} → {state_name}")
		self._real.set(state_name, context)

	def update(self, patch, state_name=None):
		target = state_name or self._current
		if target != self._current and target not in self._allowed:
			raise TransitionError(f"{self._current} → {target}")
		self._real.update(patch, state_name)

	def set_subflow(self, subflow_name, state_name, context=None):
		self._real.set_subflow(subflow_name, state_name, context)

	def exit_subflow(self, state_name=None, context=None):
		self._real.exit_subflow(state_name, context)

	def clear(self):
		self._real.clear()


def _serialize_state(s):
	return {
		"state": s.state,
		"label": s.label,
		"is_initial": int(s.is_initial or 0),
		"is_final": int(s.is_final or 0),
		"position_x": s.position_x,
		"position_y": s.position_y,
		"on_enter_script": s.on_enter_script,
	}


def _serialize_transition(t):
	return {
		"from_state": t.from_state,
		"event": t.event,
		"to_state": t.to_state,
		"button_label": t.get("button_label"),
		"confirm": t.get("confirm"),
	}


def _capture_working_copy(doc):
	return {
		"script": doc.script or "",
		"states": [_serialize_state(s) for s in (doc.states or [])],
		"transitions": [_serialize_transition(t) for t in (doc.transitions or [])],
	}


def _load_snapshot(row):
	try:
		return json.loads(row.snapshot or "{}")
	except Exception:
		return {}


def _resolve_default_snapshot(ws):
	row = next((v for v in (ws.versions or []) if v.is_default), None)
	if not row:
		return _capture_working_copy(ws)
	return _load_snapshot(row)


class WorkplaceScript(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.devices.doctype.script_reference.script_reference import ScriptReference
		from erpnext.devices.doctype.workplace_script_context_field.workplace_script_context_field import (
			WorkplaceScriptContextField,
		)
		from erpnext.devices.doctype.workplace_script_workplace.workplace_script_workplace import (
			WorkplaceScriptWorkplace,
		)

		default_version: DF.Data | None
		is_active: DF.Check
		parent_script: DF.Link | None
		printer_label_template: DF.Link | None
		printer_purpose: DF.Data | None
		requires_printer: DF.Check
		script: DF.Code | None
		script_name: DF.Data | None
		script_references: DF.Table[ScriptReference]
		context_fields: DF.Table[WorkplaceScriptContextField]
		viewing_version: DF.Data | None
		workplaces: DF.Table[WorkplaceScriptWorkplace]

	def validate(self):
		validate_refs(self)
		if self.parent_script:
			if self.workplaces:
				frappe.throw(_("Subflow scripts (with Parent Script) must not have Workplaces assigned"))
			if self.parent_script == self.name:
				frappe.throw(_("Parent Script cannot reference itself"))
		else:
			self._validate_workplaces()

		self._ensure_versions()
		self._validate_state_machine()
		self._validate_context_fields()

	def _validate_workplaces(self):
		seen = []
		for row in self.workplaces:
			if row.workplace in seen:
				frappe.throw(_("Workplace {0} is listed twice").format(row.workplace))
			seen.append(row.workplace)

		if not self.is_active:
			return

		if seen:
			taken = frappe.get_all(
				"Workplace Script Workplace",
				filters={
					"parenttype": "Workplace Script",
					"parentfield": "workplaces",
					"workplace": ["in", seen],
					"parent": ["!=", self.name],
				},
				fields=["parent", "workplace"],
			)
			for row in taken:
				script = frappe.db.get_value(
					"Workplace Script", row.parent, ["is_active", "parent_script"], as_dict=True
				)
				if not script or not script.is_active or script.parent_script:
					continue
				frappe.throw(
					_("An active Workplace Script already exists for workplace {0}: {1}").format(
						row.workplace, row.parent
					)
				)
		else:
			for name in frappe.get_all(
				"Workplace Script",
				filters={"is_active": 1, "name": ["!=", self.name], "parent_script": ["is", "not set"]},
				pluck="name",
			):
				if frappe.db.exists(
					"Workplace Script Workplace",
					{"parenttype": "Workplace Script", "parentfield": "workplaces", "parent": name},
				):
					continue
				frappe.throw(
					_("An active default Workplace Script (no workplace) already exists: {0}").format(name)
				)

	def on_update(self):
		self._sync_workplace_links()

	def _sync_workplace_links(self):
		"""Keep the read-only `Workplace.workplace_script` pointer in step with this table."""
		listed = [row.workplace for row in self.workplaces] if not self.parent_script else []

		for workplace in listed:
			if (
				self.is_active
				and frappe.db.get_value("Workplace", workplace, "workplace_script") != self.name
			):
				frappe.db.set_value(
					"Workplace", workplace, "workplace_script", self.name, update_modified=False
				)

		for workplace in frappe.get_all("Workplace", filters={"workplace_script": self.name}, pluck="name"):
			if workplace not in listed or not self.is_active:
				frappe.db.set_value("Workplace", workplace, "workplace_script", None, update_modified=False)

	def on_trash(self):
		for workplace in frappe.get_all("Workplace", filters={"workplace_script": self.name}, pluck="name"):
			frappe.db.set_value("Workplace", workplace, "workplace_script", None, update_modified=False)

	def _ensure_versions(self):
		if not self.versions:
			self.append(
				"versions",
				{
					"version": "v1",
					"is_default": 1,
					"snapshot": json.dumps(_capture_working_copy(self)),
					"created_on": frappe.utils.now_datetime(),
				},
			)
			self.default_version = "v1"
			self.viewing_version = "v1"

		defaults = [v for v in self.versions if v.is_default]
		if len(defaults) == 0:
			self.versions[0].is_default = 1
			defaults = [self.versions[0]]
		elif len(defaults) > 1:
			frappe.throw("Exactly one version must be marked as default")

		self.default_version = defaults[0].version

		if not self.viewing_version:
			self.viewing_version = self.default_version
		target = next((v for v in self.versions if v.version == self.viewing_version), None)
		if target is None:
			frappe.throw(f"Viewing version {self.viewing_version} not found")
		target.snapshot = json.dumps(_capture_working_copy(self))

	def _validate_state_machine(self):
		if not self.states and not self.transitions:
			return

		state_names = [s.state for s in self.states]
		dupes = {n for n in state_names if state_names.count(n) > 1}
		if dupes:
			frappe.throw(f"Duplicate state names: {', '.join(sorted(dupes))}")

		initials = [s for s in self.states if s.is_initial]
		if len(initials) > 1:
			frappe.throw("Only one state may be marked as Initial")

		valid = set(state_names)
		for t in self.transitions:
			if t.from_state not in valid:
				frappe.throw(f"Transition {t.idx}: from_state '{t.from_state}' is not in States")
			if t.to_state and t.to_state != "__exit__" and t.to_state not in valid:
				frappe.throw(f"Transition {t.idx}: to_state '{t.to_state}' is not in States")

	def _validate_context_fields(self):
		"""Validate the declared context contract.

		Declarations are purely descriptive for the scanner runtime — a script without any
		row behaves exactly as it did before — so everything here is skipped when the table
		is empty.
		"""
		if not self.context_fields:
			return

		keys = []
		for row in self.context_fields:
			row.key = (row.key or "").strip()
			if not row.key:
				frappe.throw(_("Context field {0}: Key is required").format(row.idx))
			keys.append(row.key)

		dupes = {k for k in keys if keys.count(k) > 1}
		if dupes:
			frappe.throw(_("Duplicate context field keys: {0}").format(", ".join(sorted(dupes))))

		snapshot_states = {s.get("state") for s in (_resolve_default_snapshot(self).get("states") or [])}
		known_states = {s.state for s in (self.states or [])} | snapshot_states

		for row in self.context_fields:
			if row.fieldtype == "Link" and not (
				(row.link_doctype or "").strip() or (row.options or "").strip()
			):
				frappe.throw(
					_("Context field {0}: Link DocType is required for a Link field").format(row.key)
				)

			if row.fieldtype == "Select" and not (row.options or "").strip():
				frappe.throw(_("Context field {0}: Options is required for a Select field").format(row.key))

			if row.is_primary and not row.app_editable:
				frappe.throw(_("Context field {0}: Primary requires App Editable").format(row.key))

			if row.is_primary and row.preserve_on_switch:
				frappe.throw(
					_(
						"Context field {0}: Primary cannot be Preserve On Switch — the primary key is always rewritten by the switch"
					).format(row.key)
				)

			editable_states = [
				line.strip() for line in (row.editable_in_states or "").splitlines() if line.strip()
			]
			if editable_states and not row.app_editable:
				frappe.throw(_("Context field {0}: Editable In States requires App Editable").format(row.key))
			for state in editable_states:
				if state not in known_states:
					frappe.throw(
						_("Context field {0}: '{1}' is not a state of this script").format(row.key, state)
					)

			enter_state = (row.enter_state or "").strip()
			if enter_state and enter_state not in known_states:
				frappe.throw(
					_("Context field {0}: Enter State '{1}' is not a state of this script").format(
						row.key, enter_state
					)
				)

			if (row.link_filters or "").strip():
				try:
					parsed = json.loads(row.link_filters)
				except ValueError:
					frappe.throw(_("Context field {0}: Link Filters is not valid JSON").format(row.key))
				if not isinstance(parsed, dict):
					frappe.throw(_("Context field {0}: Link Filters must be a JSON object").format(row.key))


@frappe.whitelist()
def get_diagram_extras(script_name):
	"""Return reachable subflows + this script's entries, for diagram enrichment.

	For a root script: subflows = its children.
	For a subflow: subflows = siblings (children of its parent_script).
	entries = this script's own Subflow Entries rows.
	"""
	this_doc = frappe.get_cached_doc("Workplace Script", script_name)
	parent = this_doc.parent_script
	if parent:
		sibling_rows = frappe.get_all(
			"Workplace Script",
			filters={"parent_script": parent, "name": ["!=", script_name]},
			fields=["name"],
		)
	else:
		sibling_rows = frappe.get_all(
			"Workplace Script",
			filters={"parent_script": script_name},
			fields=["name"],
		)

	out_subflows = []
	for sf in sibling_rows:
		try:
			doc = frappe.get_cached_doc("Workplace Script", sf.name)
			snap = _resolve_default_snapshot(doc)
			initial = next((s.get("state") for s in (snap.get("states") or []) if s.get("is_initial")), None)
		except Exception:
			initial = None
		out_subflows.append({"name": sf.name, "initial_state": initial})

	entries = frappe.get_all(
		"Workplace Script Subflow Entry",
		filters={"parent": script_name, "parenttype": "Workplace Script", "parentfield": "subflow_entries"},
		fields=["from_state", "trigger_type", "trigger_value", "target_subflow", "description"],
		order_by="idx asc",
	)
	return {"subflows": out_subflows, "entries": entries}


def run_state(script_name, e, scripts=None, handler="on_scan"):
	"""Dispatch an event to the current state's script.

	Reads states/transitions from the default version's snapshot, not the working copy.
	If Redis state is empty, falls back to the row marked as initial.

	`handler` names the function the state script must define. It defaults to `on_scan` so
	every existing scanner script body keeps working untouched; the OTDR measurement path
	passes `on_measurement`, which lets one workplace answer both a barcode scan and a
	reflectometer trace without the two handlers colliding.
	"""
	ws = frappe.get_cached_doc("Workplace Script", script_name)
	snap = _resolve_default_snapshot(ws)
	states = snap.get("states", []) or []
	transitions = snap.get("transitions", []) or []

	current = e.state.name
	state_row = None
	if current:
		state_row = next((s for s in states if s.get("state") == current), None)

	if not state_row:
		state_row = next((s for s in states if s.get("is_initial")), None)
		if not state_row:
			raise StateMachineError(f"No initial state defined on {script_name}")
		current = state_row.get("state")

	code = state_row.get("on_enter_script") or ""
	if not code.strip():
		return None

	allowed = {t["to_state"] for t in transitions if t.get("from_state") == current}
	real_proxy = e.state
	guard = _GuardedStateProxy(real_proxy, current, allowed)
	e.state = guard

	try:
		ns = {
			"frappe": frappe,
			"scripts": scripts,
			"e": e,
			"refs": load_refs("Workplace Script", script_name),
			"script_name": script_name,
		}
		exec(code, ns)

		fn = ns.get(handler)
		if not fn:
			return None
		return fn(e)
	except TransitionError as ex:
		td = None
		if scripts and hasattr(scripts, "display") and hasattr(scripts.display, "td"):
			td = scripts.display.td
		text = f"Помилка переходу\n{ex}"
		return td(text) if td else {"templateData": text}
	finally:
		e.state = real_proxy


@frappe.whitelist()
def script_for_workplace(workplace: str | None = None, include_default: int | str = 1):
	"""Name of the active root script that runs at `workplace`.

	An inactive workplace runs nothing, not even the default.

	With `include_default` the site-wide default script (the active root script with no
	workplaces) is returned when the bench names none of its own.
	"""
	if workplace:
		if not frappe.db.get_value("Workplace", workplace, "is_active"):
			return None
		rows = frappe.get_all(
			"Workplace Script Workplace",
			filters={
				"parenttype": "Workplace Script",
				"parentfield": "workplaces",
				"workplace": workplace,
			},
			pluck="parent",
		)
		for name in rows:
			script = frappe.db.get_value(
				"Workplace Script", name, ["name", "is_active", "parent_script"], as_dict=True
			)
			if script and script.is_active and not script.parent_script:
				return script.name
		from erpnext.devices import builtin_flows

		builtin = builtin_flows.for_workplace(workplace)
		if builtin:
			return builtin["name"]

	if not frappe.utils.cint(include_default):
		return None

	for name in frappe.get_all(
		"Workplace Script",
		filters={"is_active": 1, "parent_script": ["is", "not set"]},
		pluck="name",
	):
		if not frappe.db.exists(
			"Workplace Script Workplace",
			{"parenttype": "Workplace Script", "parentfield": "workplaces", "parent": name},
		):
			return name
	return None
