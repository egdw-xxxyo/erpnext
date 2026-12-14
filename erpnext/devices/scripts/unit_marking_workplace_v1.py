"""Reviewed source of truth for the `Маркування виробів` Workplace Script."""

SCRIPT_NAME = "Маркування виробів"

MAIN_SCRIPT = """
from erpnext.devices.doctype.workplace_script.workplace_script import run_state


def on_scan(e):
    return run_state("Маркування виробів", e, scripts=scripts)
"""

STATE_SCRIPT = """
from erpnext.manufacturing.flow.marking_scanner import on_scan as mark_scan


def on_scan(e):
    return mark_scan(e, "marking")
"""


def definition():
	return {
		"doctype": "Workplace Script",
		"script_name": SCRIPT_NAME,
		"is_active": 0,
		"script": MAIN_SCRIPT,
		"states": [
			{
				"state": "marking",
				"label": "Маркування",
				"is_initial": 1,
				"on_enter_script": STATE_SCRIPT,
			}
		],
		"transitions": [{"from_state": "marking", "event": "виріб", "to_state": "marking"}],
		"context_fields": [
			{
				"key": "base_item",
				"label": "Що маркуємо",
				"fieldtype": "Link",
				"link_doctype": "Item",
				"link_filters": '{"_marked_with_units": 1}',
				"show_in_app": 1,
				"app_editable": 1,
				"is_primary": 1,
				"is_required": 1,
			},
			{
				"key": "marked",
				"label": "Промарковано й вільно",
				"fieldtype": "Int",
				"show_in_app": 1,
			},
		],
	}
