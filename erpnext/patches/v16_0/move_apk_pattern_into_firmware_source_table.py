import frappe


def execute():
	"""The APK file pattern was its own field on Firmware Source; it is now a row of the
	Firmwares table (target «Mobile App»), next to the firmware files."""
	if not frappe.db.has_column("Firmware Source", "mobile_apk_pattern"):
		return
	rows = frappe.db.sql(
		"select name, mobile_apk_pattern from `tabFirmware Source` where ifnull(mobile_apk_pattern, '') != ''",
		as_dict=True,
	)
	for row in rows:
		source = frappe.get_doc("Firmware Source", row.name)
		if any(r.target_type == "Mobile App" for r in source.assets):
			continue
		source.append(
			"assets",
			{"target_type": "Mobile App", "app": "kalheon-android", "asset_pattern": row.mobile_apk_pattern},
		)
		source.save(ignore_permissions=True)
