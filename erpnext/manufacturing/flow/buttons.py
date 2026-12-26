import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import actions

STATE = "button"
QUANTITY = "Quantity"
PART = "Part"
REASON = "Reason"
TO_REPAIR = "Goes to Repair"
QTY_FIELD = "button_qty"
FIELDS = (
	"name",
	"command",
	"style",
	"asks",
	"quantity_label",
	"confirm",
	"prompt",
	"confirm_label",
	"outcome",
)


def enabled():
	return frappe.get_all("Flow Button", filters={"enabled": 1}, fields=list(FIELDS), order_by="creation asc")


def on_stage(route, operation):
	chosen = [
		row.button
		for row in frappe.get_cached_doc("Process Route", route).stage_buttons
		if row.operation == operation
	]
	known = {row.name: row for row in enabled()} if chosen else {}
	return [known[name] for name in chosen if name in known]


def of_stage(stage, name):
	found = next((row for row in on_stage(stage.parent, stage.operation) if row.name == name), None)
	if not found:
		frappe.throw(
			_("Stage {0} has no «{1}» button: enable it on the stage of the route").format(
				stage.stage_name, name
			)
		)
	return found


def by_command(command):
	return next((row for row in enabled() if row.command == command), None) if command else None


def check_answers(button, answers):
	if button.asks == QUANTITY and answers.qty in (None, ""):
		frappe.throw(prompt(button))
	if button.asks == PART and not answers.part:
		frappe.throw(prompt(button))
	if button.asks == REASON and not (answers.reason or answers.comment):
		frappe.throw(_("Choose the reason or write a comment"))


def default_prompt(asks):
	return {
		QUANTITY: _("Enter the quantity"),
		PART: _("Scan or choose the part"),
		REASON: _("Choose the reason or write a comment"),
	}[asks]


def prompt(button):
	return button.prompt or default_prompt(button.asks)


def confirm_label(button):
	return button.confirm_label or button.name


def suggested(unit, stage, button):
	if button.asks == PART:
		return 1
	return actions.suggested(unit, stage, button.name) if button.asks == QUANTITY else None


def measured_on(unit, stage):
	return not unit.serial_no and any(
		actions.measures(unit.route, stage.operation, button.name)
		for button in on_stage(unit.route, stage.operation)
	)


def quantity_label(button):
	return button.quantity_label or _("Quantity")


def view(unit, stage):
	return [
		{
			"name": button.name,
			"command": button.command,
			"style": button.style,
			"asks": button.asks or None,
			"confirm": button.confirm or None,
			"prompt": prompt(button) if button.asks else None,
			"confirm_label": confirm_label(button),
			"quantity_label": quantity_label(button),
			"suggested": suggested(unit, stage, button),
		}
		for button in on_stage(unit.route, stage.operation)
	]


def in_session(context):
	name = context.get("button")
	return next((row for row in enabled() if row.name == name), None) if name else None


def session_fields(script, frame):
	button = in_session(frame.get("context") or {}) if frame.get("state") == STATE else None
	if not button or button.asks not in (QUANTITY, PART):
		return []
	return [
		{
			"key": QTY_FIELD,
			"label": quantity_label(button),
			"fieldtype": "Float",
			"show_in_app": 1,
			"app_editable": 1,
			"editable_in_states": STATE,
		}
	]


def commands(in_stage, idle):
	return [
		(
			in_stage,
			button.command,
			STATE if button.asks else idle if button.outcome == TO_REPAIR else in_stage,
			None if button.asks else button.confirm or None,
			button.name,
		)
		for button in enabled()
	]


def answered(context, part=None):
	return frappe._dict(
		qty=flt(context.get(QTY_FIELD)) if context.get(QTY_FIELD) not in (None, "") else None,
		part=part,
		reason=context.get("repair_reason") or None,
		comment=(context.get("repair_comment") or "").strip() or None,
	)


@frappe.whitelist()
def available():
	frappe.has_permission("Process Route", "read", throw=True)
	return [
		{key: row[key] for key in ("name", "style", "asks", "outcome")}
		for row in frappe.get_all(
			"Flow Button",
			filters={"enabled": 1},
			fields=["name", "style", "asks", "outcome"],
			order_by="creation asc",
		)
	]
