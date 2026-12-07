import frappe
from frappe.utils.password import get_decrypted_password

SOURCE = "Kalheon Android"


def _old_value(field):
	"""The fields left the doctype, so `get_single_value` would refuse them; read the row."""
	rows = frappe.db.sql(
		"select value from `tabSingles` where doctype = %s and field = %s",
		("Mobile App Settings", field),
	)
	return rows[0][0] if rows else None


def execute():
	"""The Android app's GitHub repository and token moved from Mobile App Settings into a
	Firmware Source, so one place holds every release repository."""
	if frappe.db.get_single_value("Mobile App Settings", "release_source"):
		return

	repo = (_old_value("github_repo") or "").strip().strip("/")
	if not repo:
		return

	token = get_decrypted_password(
		"Mobile App Settings", "Mobile App Settings", "github_token", raise_exception=False
	)
	enabled = _old_value("enabled")

	if not frappe.db.exists("Firmware Source", SOURCE):
		frappe.get_doc(
			{
				"doctype": "Firmware Source",
				"source_name": SOURCE,
				"enabled": 1 if enabled is None else int(enabled),
				"repository_url": f"https://github.com/{repo}",
				"include_prereleases": 0,
				"token": token,
				"assets": [{"target_type": "Mobile App", "app": "kalheon-android", "asset_pattern": "*.apk"}],
			}
		).insert(ignore_permissions=True)
	frappe.db.set_single_value("Mobile App Settings", "release_source", SOURCE)
