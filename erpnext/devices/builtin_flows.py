import frappe

FIELD_DEFAULTS = {
	"link_doctype": None,
	"options": None,
	"default_value": None,
	"show_in_app": 0,
	"app_editable": 0,
	"is_primary": 0,
	"is_required": 0,
	"preserve_on_switch": 0,
	"blocks_switch": 0,
	"keep_on_timeout": 0,
	"editable_in_states": None,
	"enter_state": None,
	"link_filters": None,
	"link_order_by": None,
	"description": None,
}


def _specs():
	return [frappe.get_attr(path)() for path in frappe.get_hooks("builtin_workplace_flows")]


def named(name):
	return next((spec for spec in _specs() if spec["name"] == name), None) if name else None


def for_workplace(workplace):
	return next((spec for spec in _specs() if spec["applies"](workplace)), None) if workplace else None


def script_row(spec):
	return frappe._dict(
		name=spec["name"], script=None, builtin=1, otdr_session=int(bool(spec.get("otdr_session")))
	)


def initial_state(spec):
	return next((row["state"] for row in spec["states"] if row.get("is_initial")), None)


def state_label(spec, state):
	return next((row.get("label") for row in spec["states"] if row["state"] == state), None)


def states(spec):
	return {row["state"] for row in spec["states"]}


def context_fields(spec):
	return [frappe._dict({**FIELD_DEFAULTS, **row}) for row in spec["context_fields"]]


def transitions(spec, state):
	return [
		{"event": row[1], "to_state": row[2], **dict(zip(("confirm", "button_label"), row[3:], strict=False))}
		for row in spec["commands"]
		if row[0] == (state or initial_state(spec))
	]


def run(spec, handler, event):
	return spec[handler](event)
