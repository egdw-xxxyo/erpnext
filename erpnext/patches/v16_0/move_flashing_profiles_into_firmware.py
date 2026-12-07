import json

import frappe

SERIAL_REGEX = r"[A-Z0-9][A-Z0-9 .\-:/_+]*"


def execute():
	"""Flashing Profile is gone: each Firmware now carries its own flash configuration (JSON) and
	input fields. Copy what the profile said into every firmware that used it, then drop the
	doctype."""
	if not frappe.db.table_exists("Flashing Profile"):
		return

	if frappe.db.has_column("Firmware", "flashing_profile"):
		firmwares = frappe.db.sql(
			"select name, flashing_profile from `tabFirmware` where ifnull(flashing_profile, '') != ''",
			as_dict=True,
		)
		for row in firmwares:
			_migrate(row.name, row.flashing_profile)

	frappe.delete_doc("DocType", "Flashing Profile", force=True, ignore_missing=True)


def _migrate(firmware, profile_name):
	profile = frappe.db.sql(
		"select * from `tabFlashing Profile` where name = %s", profile_name, as_dict=True
	)
	if not profile:
		return
	profile = profile[0]

	doc = frappe.get_doc("Firmware", firmware)
	if (doc.flash_config or "").strip():
		return

	config = {
		"target": {"family_id": profile.family_id, "flash_base": profile.flash_base},
		"writes": [
			{
				"name": "Serial record",
				"offset": profile.serial_offset,
				"magic": profile.serial_magic,
				"fields": [{"encoding": "ascii", "value": "{serial}", "terminator": "nul"}],
			}
		],
		"verify": {
			"mode": profile.verify_mode,
			"pattern": profile.verify_pattern,
			"baud": profile.verify_baud,
			"timeout": profile.verify_timeout,
		},
		"instructions": profile.instructions or "",
	}
	doc.flash_config = json.dumps(config, indent=1, ensure_ascii=False)
	if not any(row.key == "serial" for row in doc.inputs):
		doc.append(
			"inputs",
			{
				"key": "serial",
				"label": "Board Serial",
				"input_type": "Text",
				"required": 1,
				"max_length": profile.serial_max_length,
				"uppercase": 1,
				"regex": SERIAL_REGEX,
				"identifier": 1,
				"from_work_order": 1,
			},
		)
	doc.save(ignore_permissions=True)
