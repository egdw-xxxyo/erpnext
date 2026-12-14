import frappe

from erpnext.devices.scripts import fo_reel_workplace_v1
from erpnext.manufacturing.fo.inventory import REASONS
from erpnext.manufacturing.fo.piece_session import COMMANDS as PIECE_COMMANDS
from erpnext.manufacturing.fo.reel_scanner import COMMANDS as REEL_COMMANDS
from erpnext.manufacturing.fo.reels import (
	LOSS_PARAMETER,
	REEL_INSPECTION_TEMPLATE,
	REEL_LOSS_LIMIT,
	THICKNESS_ATTRIBUTE,
)
from erpnext.manufacturing.fo.scanner import COMMANDS


def seed_scanner_commands():
	missing = [
		(barcode, label, description)
		for barcode, (label, description) in {**COMMANDS, **REEL_COMMANDS, **PIECE_COMMANDS}.items()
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


def _free_name(label):
	return f"{label} (FO)" if frappe.db.exists("Scanner Command", label) else label


def seed_scripts():
	definitions = [
		fo_reel_workplace_v1.receiving(),
		fo_reel_workplace_v1.inspection(),
		fo_reel_workplace_v1.inventory(),
	]
	missing = [d for d in definitions if not frappe.db.exists("Workplace Script", d["script_name"])]
	[frappe.get_doc(d).insert(ignore_permissions=True) for d in missing]
	return [d["script_name"] for d in missing]


def seed_loss_parameter():
	if frappe.db.exists("Quality Inspection Parameter", LOSS_PARAMETER):
		return False
	frappe.get_doc({"doctype": "Quality Inspection Parameter", "parameter": LOSS_PARAMETER}).insert(
		ignore_permissions=True
	)
	return True


def seed_reel_template():
	if frappe.db.exists("Quality Inspection Template", REEL_INSPECTION_TEMPLATE):
		return False
	frappe.get_doc(
		{
			"doctype": "Quality Inspection Template",
			"quality_inspection_template_name": REEL_INSPECTION_TEMPLATE,
			"item_quality_inspection_parameter": [
				{"specification": LOSS_PARAMETER, "numeric": 1, "min_value": 0, "max_value": REEL_LOSS_LIMIT}
			],
		}
	).insert(ignore_permissions=True)
	return True


def seed_thickness_attribute():
	if frappe.db.exists("Item Attribute", THICKNESS_ATTRIBUTE):
		return False
	frappe.get_doc(
		{
			"doctype": "Item Attribute",
			"attribute_name": THICKNESS_ATTRIBUTE,
			"item_attribute_values": [{"attribute_value": value, "abbr": value} for value in ("200", "250")],
		}
	).insert(ignore_permissions=True)
	return True


def seed_disposal_reasons():
	missing = [(name, comment) for name, comment in REASONS if not frappe.db.exists("Disposal Reason", name)]
	[
		frappe.get_doc({"doctype": "Disposal Reason", "reason_name": name, "needs_comment": comment}).insert(
			ignore_permissions=True
		)
		for name, comment in missing
	]
	return [name for name, _comment in missing]


def setup():
	seed_disposal_reasons()
	seed_thickness_attribute()
	seed_loss_parameter()
	seed_reel_template()
	seed_scanner_commands()
	seed_scripts()
