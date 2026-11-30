import fnmatch
import logging
import re
from urllib.parse import urlparse

import frappe
import requests
from frappe import _
from frappe.model.document import Document
from frappe.utils import md_to_html, now_datetime

log = logging.getLogger(__name__)

TIMEOUT = 60
PAGE_SIZE = 50


class FirmwareSource(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.manufacturing.doctype.firmware_source_asset.firmware_source_asset import (
			FirmwareSourceAsset,
		)

		assets: DF.Table[FirmwareSourceAsset]
		enabled: DF.Check
		include_prereleases: DF.Check
		last_error: DF.SmallText | None
		last_synced_on: DF.Datetime | None
		repository_url: DF.Data
		source_name: DF.Data
		token: DF.Password | None

	def validate(self):
		self.repository_url = (self.repository_url or "").strip().rstrip("/")
		self.repository_url = re.sub(r"/releases(/.*)?$", "", self.repository_url)
		self.repository()
		for row in self.assets:
			try:
				re.compile(row.version_regex or "")
			except re.error as e:
				frappe.throw(_("Row {0}: invalid version regex: {1}").format(row.idx, e))

	def repository(self):
		"""(api_root, owner/name, is_github) from the pasted repository page URL."""
		parsed = urlparse(self.repository_url)
		parts = [p for p in parsed.path.split("/") if p]
		if not parsed.scheme or not parsed.netloc or len(parts) < 2:
			frappe.throw(_("Repository URL must look like https://host/owner/name"))
		repo = "/".join(parts[-2:])
		root = f"{parsed.scheme}://{parsed.netloc}" + ("/" + "/".join(parts[:-2]) if parts[:-2] else "")
		if parsed.netloc.lower() in ("github.com", "www.github.com"):
			return "https://api.github.com", repo, True
		return f"{root}/api/v1", repo, False

	def headers(self, github, download=False):
		token = self.get_password("token", raise_exception=False)
		headers = {}
		if token:
			headers["Authorization"] = f"Bearer {token}" if github else f"token {token}"
		if github:
			headers["Accept"] = "application/octet-stream" if download else "application/vnd.github+json"
		return headers

	def fetch_releases(self):
		api, repo, github = self.repository()
		resp = requests.get(
			f"{api}/repos/{repo}/releases",
			params={"limit": PAGE_SIZE, "per_page": PAGE_SIZE},
			headers=self.headers(github),
			timeout=TIMEOUT,
		)
		resp.raise_for_status()
		return resp.json()

	def download(self, asset):
		_api, _repo, github = self.repository()
		url = asset.get("url") if github else asset.get("browser_download_url")
		resp = requests.get(url, headers=self.headers(github, download=True), timeout=TIMEOUT)
		resp.raise_for_status()
		return resp.content

	def sync(self):
		"""Import every mapped release file that has no Firmware Version yet, as a Draft."""
		created, errors = [], []
		try:
			releases = self.fetch_releases()
		except Exception as e:
			return self.finish(created, [f"{type(e).__name__}: {e}"])

		for release in reversed(releases):
			if release.get("draft") or (release.get("prerelease") and not self.include_prereleases):
				continue
			for row in self.assets:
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
		if not asset or frappe.db.exists("Firmware Version", {"firmware": row.firmware, "source_tag": tag}):
			return None

		version = tag
		if row.version_regex:
			match = re.search(row.version_regex, asset["name"])
			if match:
				version = match.group(1) if match.groups() else match.group(0)
		if frappe.db.exists("Firmware Version", {"firmware": row.firmware, "version": version}):
			return None

		content = self.download(asset)
		file_doc = frappe.get_doc(
			{"doctype": "File", "file_name": asset["name"], "content": content, "is_private": 1}
		).insert(ignore_permissions=True)
		version_doc = frappe.get_doc(
			{
				"doctype": "Firmware Version",
				"firmware": row.firmware,
				"version": version,
				"status": "Draft",
				"file": file_doc.file_url,
				"source": self.name,
				"source_tag": tag,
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
