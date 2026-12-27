import ast
import json
from pathlib import Path

import frappe

from erpnext.devices.scripts import unit_marking_workplace_v1
from erpnext.manufacturing.flow.blank_post import COMMANDS as BLANK_COMMANDS
from erpnext.manufacturing.flow.counted import COMMANDS as COUNT_COMMANDS
from erpnext.manufacturing.flow.scanner import COMMANDS
from erpnext.stock.warehouse_flow import COMMANDS as WAREHOUSE_COMMANDS


def _free_name(label):
	return f"{label} (PU)" if frappe.db.exists("Scanner Command", label) else label


def seed_scanner_commands():
	missing = [
		(barcode, label, description)
		for barcode, (label, description) in {
			**COMMANDS,
			**BLANK_COMMANDS,
			**COUNT_COMMANDS,
			**WAREHOUSE_COMMANDS,
		}.items()
		if not frappe.db.exists("Scanner Command", {"barcode_id": barcode})
	]
	[
		frappe.get_doc(
			{
				"doctype": "Scanner Command",
				"name": _free_name(label),
				"barcode_id": barcode,
				"description": description,
			}
		).insert(ignore_permissions=True)
		for barcode, label, description in missing
	]
	return [barcode for barcode, _label, _description in missing]


def seed_scripts():
	definitions = [unit_marking_workplace_v1.definition()]
	missing = [d for d in definitions if not frappe.db.exists("Workplace Script", d["script_name"])]
	[frappe.get_doc(d).insert(ignore_permissions=True) for d in missing]
	return [d["script_name"] for d in missing]


HOOK_SEEDS = Path(__file__).parent / "hook_seeds"


def _hook_meta(script):
	return next(
		ast.literal_eval(node.value)
		for node in ast.parse(script).body
		if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "HOOK" for t in node.targets)
	)


def _hook_doc(path):
	script = path.read_text()
	meta = _hook_meta(script)
	return {
		"doctype": "Flow Hook",
		"hook_key": path.stem,
		"label": meta["label"],
		"description": meta.get("description"),
		"tracks": meta.get("tracks", "Unit"),
		"params": [
			{
				**param,
				"link_filters": json.dumps(param["link_filters"]) if param.get("link_filters") else None,
			}
			for param in meta.get("params", [])
		],
		"events": [{"event": event} for event in meta["events"]],
		"script": script,
	}


def hook_seed(name):
	return _hook_doc(HOOK_SEEDS / f"{name}.py")


BUTTONS = [
	{
		"button_name": "Обрив",
		"command": "CMD-PU-BREAK",
		"style": "Problem",
		"asks": "Quantity",
		"quantity_label": "Обрив: лишається на виробі",
		"prompt": "Введіть, скільки матеріалу лишається на виробі, і натисніть «Записати обрив»",
		"confirm_label": "Записати обрив",
		"outcome": "Goes to Repair",
		"description": "Етап виробу: обрив волокна, залишок повертається на бобіну",
	},
	{
		"button_name": "Непридатна деталь",
		"command": "CMD-PU-UNFIT",
		"style": "Problem",
		"asks": "Part",
		"quantity_label": "Скільки непридатних",
		"prompt": "Оберіть деталь або проскануйте її",
		"confirm_label": "Списати",
		"outcome": "Stays on the Stage",
		"description": "Етап виробу: списати некондиційну деталь понад норму",
	},
]


def seed_buttons():
	missing = [row for row in BUTTONS if not frappe.db.exists("Flow Button", {"command": row["command"]})]
	[
		frappe.get_doc({"doctype": "Flow Button", "enabled": 1, **row}).insert(ignore_permissions=True)
		for row in missing
	]
	return [row["button_name"] for row in missing]


def seed_hooks():
	missing = [
		path for path in sorted(HOOK_SEEDS.glob("*.py")) if not frappe.db.exists("Flow Hook", path.stem)
	]
	[frappe.get_doc(_hook_doc(path)).insert(ignore_permissions=True) for path in missing]
	return [path.stem for path in missing]


def setup():
	seed_scanner_commands()
	seed_scripts()
	seed_hooks()
	seed_buttons()
