import fnmatch
import logging
import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import md_to_html, now_datetime

from erpnext.devices import release_client

log = logging.getLogger(__name__)


class FirmwareSource(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.manufacturing.doctype.firmware_source_asset.firmware_source_asset import (
			FirmwareSourceAsset,
		)

		auto_release: DF.Check
		assets: DF.Table[FirmwareSourceAsset]
		enabled: DF.Check
		include_prereleases: DF.Check
		last_error: DF.SmallText | None
		last_synced_on: DF.Datetime | None
		repository_url: DF.Data
		source_name: DF.Data
		token: DF.Password | None

	def validate(self):
		self.repository_url = release_client.normalize_url(self.repository_url)
		release_client.parse_repository(self.repository_url)
		for row in self.assets:
			try:
				re.compile(row.version_regex or "")
			except re.error as e:
				frappe.throw(_("Row {0}: invalid version regex: {1}").format(row.idx, e))

	def access_token(self):
		return self.get_password("token", raise_exception=False) or frappe.conf.get("github_token")

	def fetch_releases(self):
		return release_client.fetch_releases(self.repository_url, self.access_token())

	def download(self, asset):
		return release_client.download_asset(self.repository_url, self.access_token(), asset)

	def sync(self):
		"""Import every mapped release file that has no Firmware Version yet, as a Draft."""
		created, errors = [], []
		try:
			releases = self.fetch_releases()
		except Exception as e:
			return self.finish(created, [f"{type(e).__name__}: {e}"])

		from erpnext.devices.doctype.mobile_app_release.mobile_app_release import mirror_apk

		for row in self.assets:
			if row.target_type == "Mobile App":
				error = mirror_apk(self, releases, row)
				if error:
					errors.append(error)

		for release in reversed(releases):
			if release.get("draft") or (release.get("prerelease") and not self.include_prereleases):
				continue
			for row in self.assets:
				if row.target_type == "Mobile App":
					continue
				try:
					name = self.import_asset(release, row)
					if name:
						created.append(name)
				except Exception as e:
					frappe.db.rollback()
					errors.append(f"{release.get('tag_name')} / {row.firmware}: {e}")
					log.exception("firmware import failed")
		return self.finish(created, errors)

	def import_asset(self, release, row):
		tag = release.get("tag_name") or ""
		pattern = row.asset_pattern.strip().lower()
		asset = next(
			(
				a
				for a in release.get("assets") or []
				if fnmatch.fnmatch((a.get("name") or "").lower(), pattern)
			),
			None,
		)
		if not asset:
			return None
		existing = frappe.db.get_value(
			"Firmware Version", {"firmware": row.firmware, "source_tag": tag}, "name"
		)
		if existing:
			frappe.db.set_value(
				"Firmware Version", existing, "source_status", release_status(release), update_modified=False
			)
			return None

		version = tag
		if row.version_regex:
			match = re.search(row.version_regex, asset["name"])
			if match:
				version = match.group(1) if match.groups() else match.group(0)
		if frappe.db.exists("Firmware Version", {"firmware": row.firmware, "version": version}):
			return None

		content = self.download(asset)
		with release_client.unlimited_file_size():
			file_doc = frappe.get_doc(
				{"doctype": "File", "file_name": asset["name"], "content": content, "is_private": 1}
			).insert(ignore_permissions=True)
		version_doc = frappe.get_doc(
			{
				"doctype": "Firmware Version",
				"firmware": row.firmware,
				"version": version,
				"status": "Released" if self.auto_release else "Draft",
				"file": file_doc.file_url,
				"source": self.name,
				"source_tag": tag,
				"source_status": release_status(release),
				"release_notes": md_to_html(release.get("body") or ""),
			}
		).insert(ignore_permissions=True)
		file_doc.db_set(
			{
				"attached_to_doctype": "Firmware Version",
				"attached_to_name": version_doc.name,
				"attached_to_field": "file",
			},
			update_modified=False,
		)
		frappe.db.commit()
		return version_doc.name

	def finish(self, created, errors):
		message = "\n".join(errors)[:1000] or None
		self.db_set({"last_synced_on": now_datetime(), "last_error": message}, update_modified=False)
		frappe.db.commit()
		return {"created": created, "error": message}


def release_status(release):
	return "Pre-release" if release.get("prerelease") else "Release"


def match_asset(release, row):
	"""The release file a table row picks, or None."""
	pattern = row.asset_pattern.strip().lower()
	return next(
		(a for a in release.get("assets") or [] if fnmatch.fnmatch((a.get("name") or "").lower(), pattern)),
		None,
	)


@frappe.whitelist()
def preview_files(name, releases=5):
	"""What the latest releases contain and which table row picks each file, for tuning patterns."""
	frappe.only_for(("System Manager", "Manufacturing Manager"))
	source = frappe.get_doc("Firmware Source", name)
	rows = []
	for release in source.fetch_releases()[: int(releases)]:
		picked = {}
		for row in source.assets:
			asset = match_asset(release, row)
			if asset:
				picked[asset["name"]] = row.firmware if row.target_type == "Firmware" else row.app
		state = (
			_("Draft")
			if release.get("draft")
			else _("Pre-release")
			if release.get("prerelease")
			else _("Stable")
		)
		for asset in release.get("assets") or [{"name": ""}]:
			rows.append(
				{
					"release": release.get("tag_name"),
					"state": state,
					"file": asset["name"],
					"size": asset.get("size"),
					"target": picked.get(asset["name"], ""),
				}
			)
	return rows


@frappe.whitelist()
def sync_now(name):
	frappe.only_for(("System Manager", "Manufacturing Manager"))
	return frappe.get_doc("Firmware Source", name).sync()


def poll_sources():
	"""Hourly: pull new releases of every enabled source. Never raises."""
	for name in frappe.get_all("Firmware Source", filters={"enabled": 1}, pluck="name"):
		try:
			frappe.get_doc("Firmware Source", name).sync()
		except Exception:
			frappe.log_error(title=f"Firmware source sync failed: {name}", message=frappe.get_traceback())
