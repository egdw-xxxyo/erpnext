# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Published builds of the companion mobile apps.

The APK lives on this site, not on GitHub: the mobile app talks to ERPNext only, and the
release repository is private, so a device could not fetch a GitHub asset even if it wanted
to. `mirror_apk` (run by the Firmware Source that points at the release repository) mirrors the newest release here once an hour; attaching an APK to
a release by hand works just as well and needs no token.
"""

import fnmatch
import logging

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime
from frappe.utils.file_manager import save_file

from erpnext.devices import release_client
from erpnext.devices.app_version import _version_tuple

log = logging.getLogger(__name__)

DEFAULT_APP = "kalheon-android"


class MobileAppRelease(Document):
	def validate(self):
		self.version = (self.version or "").strip().lstrip("vV")


def latest_release(app=DEFAULT_APP):
	"""Newest active release with an APK, by version number.

	Sorted in Python rather than SQL: "0.4.9" sorts after "0.4.10" as a string, and these
	version numbers are already past that point.
	"""
	rows = frappe.get_all(
		"Mobile App Release",
		filters={"app": app, "is_active": 1},
		fields=["name", "version", "apk", "apk_size", "release_notes", "published_on"],
	)
	rows = [r for r in rows if r.apk and _version_tuple(r.version)]
	if not rows:
		return None
	return max(rows, key=lambda r: _version_tuple(r.version))


def mirror_apk(source, releases, row):
	"""Mirror the newest stable release's APK into a Mobile App Release.

	Called by `Firmware Source.sync` (hourly, or from the buttons) with the releases it already
	fetched. Never raises: failures land in Mobile App Settings where an admin sees them, and
	the error text is returned so the source records it too.
	"""
	try:
		release = next((r for r in releases if not r.get("draft") and not r.get("prerelease")), None)
		if not release:
			return _fail(_("No published release in the repository"))
		version = (release.get("tag_name") or "").strip().lstrip("vV")
		if not version:
			return _fail(_("Latest GitHub release has no tag"))

		app = row.app or DEFAULT_APP
		name = f"{app}-{version}"
		if frappe.db.get_value("Mobile App Release", name, "apk"):
			_record(latest=version)
			return None

		pattern = row.asset_pattern.strip().lower()
		asset = next(
			(a for a in release.get("assets") or [] if fnmatch.fnmatch((a.get("name") or "").lower(), pattern)),
			None,
		)
		if not asset:
			return _fail(_("Release {0} has no file matching {1}").format(version, row.asset_pattern))

		content = source.download(asset)
		doc = _upsert_release(name, app, version, release, asset, content)
		_record(latest=doc.version)
		log.info("mobile app release %s mirrored (%s bytes)", doc.version, doc.apk_size)
		return None
	except Exception as e:
		frappe.log_error(title="Mobile app release poll failed", message=frappe.get_traceback())
		return _fail(str(e)[:500])


def _fail(message):
	_record(error=message)
	return message


def _published_on(value):
	"""GitHub timestamps are ISO-8601 UTC with a trailing `Z`, which MariaDB rejects for a
	Datetime column (\"Incorrect datetime value\"), taking the whole release insert with
	it. Store it as a naive UTC datetime."""
	if not value:
		return None
	parsed = get_datetime(str(value).replace("Z", "+00:00"))
	if parsed is None:
		return None
	return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _upsert_release(name, app, version, release, asset, content):
	if frappe.db.exists("Mobile App Release", name):
		doc = frappe.get_doc("Mobile App Release", name)
	else:
		doc = frappe.new_doc("Mobile App Release")
		doc.app = app
		doc.version = version
	doc.tag = release.get("tag_name")
	doc.release_notes = (release.get("body") or "")[:5000]
	doc.published_on = _published_on(release.get("published_at"))
	doc.github_asset_id = str(asset.get("id") or "")
	doc.is_active = 1
	doc.save(ignore_permissions=True)

	# Public on purpose: the device downloads the APK before it has any session with the
	# file, and the installer follows redirects a login page would break.
	with release_client.unlimited_file_size():
		file_doc = save_file(asset["name"], content, doc.doctype, doc.name, is_private=0)
	doc.db_set("apk", file_doc.file_url, update_modified=False)
	doc.db_set("apk_size", len(content), update_modified=False)
	doc.reload()
	return doc


def _record(latest=None, error=None):
	"""Poller bookkeeping on the single doctype (set_single_value, not db_set — a Single
	has no row of its own to update)."""
	values = {"last_polled_on": now_datetime(), "last_error": error}
	if latest:
		values["latest_version"] = latest
	for field, value in values.items():
		frappe.db.set_single_value("Mobile App Settings", field, value)
