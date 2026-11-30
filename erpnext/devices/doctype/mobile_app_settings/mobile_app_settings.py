# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class MobileAppSettings(Document):
	pass


@frappe.whitelist()
def poll_now():
	"""Sync the linked Firmware Source on demand, from the button on this settings page.

	The scheduler is the normal path; this exists because after changing the token or
	publishing a release nobody wants to wait up to an hour to see whether it worked.
	`mirror_apk` never raises — it records failures on the Single — so read the result back
	off the document and let the client show it.
	"""
	frappe.only_for("System Manager")

	source = frappe.db.get_single_value("Mobile App Settings", "release_source")
	if not source:
		frappe.throw(_("Choose a Release Source first"))
	frappe.get_doc("Firmware Source", source).sync()
	settings = frappe.get_single("Mobile App Settings")
	return {
		"latest_version": settings.latest_version,
		"last_error": settings.last_error,
		"last_polled_on": str(settings.last_polled_on) if settings.last_polled_on else None,
	}
