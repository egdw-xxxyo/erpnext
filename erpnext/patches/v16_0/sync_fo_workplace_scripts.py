import frappe

from erpnext.devices.scripts import fo_reel_workplace_v1

SYNCED_FIELD_KEYS = ("label", "link_filters", "is_required", "description")
RETIRED_FIELD_KEYS = ("thickness",)


def _synced_field(existing, field):
	row = existing.get(field["key"])
	if not row:
		return field
	return {
		**{
			k: v
			for k, v in row.as_dict().items()
			if k not in ("name", "idx", "parent", "parentfield", "parenttype")
		},
		**{key: field.get(key) or (0 if key == "is_required" else None) for key in SYNCED_FIELD_KEYS},
	}


def _sync_fields(doc, fields):
	kept = [row for row in doc.context_fields if row.key not in RETIRED_FIELD_KEYS]
	existing = {row.key: row for row in kept}
	wanted = {field["key"] for field in fields}
	ordered = [_synced_field(existing, field) for field in fields]
	extra = [
		_synced_field(existing, {"key": row.key, **row.as_dict()}) for row in kept if row.key not in wanted
	]
	doc.set("context_fields", [])
	[doc.append("context_fields", row) for row in [*ordered, *extra]]


TRANSITION_KEYS = ("from_state", "event", "to_state", "button_label", "confirm")


def _sync_states(doc, states):
	present = {row.state for row in doc.states}
	[doc.append("states", state) for state in states if state["state"] not in present]
	bodies = {row["state"]: row.get("on_enter_script") for row in states}
	[row.set("on_enter_script", bodies[row.state]) for row in doc.states if bodies.get(row.state)]


def _sync(definition):
	if not frappe.db.exists("Workplace Script", definition["script_name"]):
		return
	doc = frappe.get_doc("Workplace Script", definition["script_name"])
	doc.script = definition["script"]
	_sync_states(doc, definition["states"])
	_sync_fields(doc, definition["context_fields"])
	doc.set("transitions", [])
	[
		doc.append("transitions", {key: row.get(key) for key in TRANSITION_KEYS})
		for row in definition["transitions"]
	]
	doc.flags.ignore_permissions = True
	doc.save()


OPEN_STATES = {"receiving": "reel_open", "inventory": "piece_open"}


def _move_open_sessions():
	from erpnext.devices import otdr_target
	from erpnext.devices.doctype.scanner.scanner_api import _get_workplace_script
	from erpnext.manufacturing.fo.piece_session import OPEN

	scripts = {fo_reel_workplace_v1.RECEIVING_SCRIPT, fo_reel_workplace_v1.INVENTORY_SCRIPT}
	scanners = frappe.get_all("Scanner", filters={"is_active": 1}, fields=["name", "workplace"])
	frames = {
		row.name: otdr_target.session_frame(row.name)
		for row in scanners
		if row.workplace and getattr(_get_workplace_script(row.workplace), "name", None) in scripts
	}
	[
		otdr_target.save_frame(name, {**frame, "state": OPEN_STATES[frame.get("state")]})
		for name, frame in frames.items()
		if frame.get("state") in OPEN_STATES and (frame.get("context") or {}).get(OPEN)
	]


def execute():
	from erpnext.manufacturing.fo.setup import seed_scanner_commands

	frappe.reload_doc("devices", "doctype", "workplace_script_transition")
	seed_scanner_commands()
	[_sync(definition) for definition in (fo_reel_workplace_v1.receiving(), fo_reel_workplace_v1.inventory())]
	_move_open_sessions()
