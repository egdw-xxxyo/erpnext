"""Release-hosting transport shared by every feature that pulls builds from a repository:
firmware versions and the mobile app APK. GitHub and Gitea (self-hosted) are supported."""

import re
import sys
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlparse

import frappe
import requests
from frappe import _

TIMEOUT = 60
PAGE_SIZE = 50


def normalize_url(url):
	url = (url or "").strip().rstrip("/")
	return re.sub(r"/releases(/.*)?$", "", url)


def parse_repository(url):
	"""(api_root, owner/name, is_github) from a repository page URL."""
	parsed = urlparse(url or "")
	parts = [p for p in parsed.path.split("/") if p]
	if not parsed.scheme or not parsed.netloc or len(parts) < 2:
		frappe.throw(_("Repository URL must look like https://host/owner/name"))
	repo = "/".join(parts[-2:])
	if parsed.netloc.lower() in ("github.com", "www.github.com"):
		return "https://api.github.com", repo, True
	root = f"{parsed.scheme}://{parsed.netloc}" + ("/" + "/".join(parts[:-2]) if parts[:-2] else "")
	return f"{root}/api/v1", repo, False


def _headers(token, github, download=False):
	headers = {}
	if token:
		headers["Authorization"] = f"Bearer {token}" if github else f"token {token}"
	if github:
		headers["Accept"] = "application/octet-stream" if download else "application/vnd.github+json"
	return headers


def fetch_releases(url, token):
	"""Published releases, newest first."""
	api, repo, github = parse_repository(url)
	resp = requests.get(
		f"{api}/repos/{repo}/releases",
		params={"limit": PAGE_SIZE, "per_page": PAGE_SIZE},
		headers=_headers(token, github),
		timeout=TIMEOUT,
	)
	resp.raise_for_status()
	return resp.json()


def download_asset(url, token, asset):
	"""Bytes of a release file. Private-repo assets on GitHub only come through the API url
	with an octet-stream Accept header; browser_download_url would answer 404."""
	_api, _repo, github = parse_repository(url)
	target = asset.get("url") if github else asset.get("browser_download_url")
	resp = requests.get(target, headers=_headers(token, github, download=True), timeout=TIMEOUT)
	resp.raise_for_status()
	return resp.content


@contextmanager
def unlimited_file_size():
	"""Store a release file the site itself fetched.

	The upload limit in System Settings exists for what users send in; an APK mirrored from our own
	repository is routinely larger and would otherwise be refused ("File size exceeded the maximum
	allowed size"). Both `save_file` and `File.insert` look the limit up at call time.
	"""
	with patch("frappe.core.api.file.get_max_file_size", lambda: sys.maxsize):
		yield
