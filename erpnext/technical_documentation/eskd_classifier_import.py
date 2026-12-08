# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""Load the ESKD classifier (ОК 012-93) from a `;`-separated CSV.

Rows are written straight to the table and the nested set is rebuilt once at the end:
saving 72 thousand nodes one by one would recompute `lft`/`rgt` on every insert.

The file is the source of the original values. Each node keeps them in `original_title`
and `original_title_source`; `title` follows the file only while nobody has overridden it,
so a re-import never clobbers a reviewed title, and reverting a node is copying the
original back.
"""

import csv
import io

import frappe
from frappe import _
from frappe.utils import cint, now
from frappe.utils.nestedset import rebuild_tree

from erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier import (
	CODE_RE,
	DOCTYPE,
	level_of,
	parent_of,
)

IMPORT_ROLES = ("System Manager", "Technical Documentation Manager")
REQUIRED_COLUMNS = {"code", "title"}
TITLE_SOURCES = {
	"Ручна": "Manual Title",
	"Машинний переклад": "Machine Translation",
	"Службова": "Service Title",
}
COMMIT_EVERY = 2000


@frappe.whitelist()
def import_classifier(file_url: str):
	frappe.only_for(IMPORT_ROLES)
	file_name = frappe.db.get_value("File", {"file_url": file_url}, "name")
	if not file_name:
		frappe.throw(_("File {0} not found").format(file_url))
	frappe.enqueue(
		run_import,
		queue="long",
		timeout=7200,
		file_name=file_name,
		user=frappe.session.user,
		enqueue_after_commit=True,
	)


def run_import(file_name, user=None):
	try:
		content = frappe.get_doc("File", file_name).get_content()
		if isinstance(content, bytes):
			content = content.decode("utf-8-sig")
		summary = import_rows(parse(content.lstrip("﻿")))
		message = _("ESKD classifier imported: {0} created, {1} updated, {2} skipped").format(
			summary["created"], summary["updated"], len(summary["skipped"])
		)
		if summary["skipped"]:
			message += "<br>" + "<br>".join(frappe.utils.escape_html(s) for s in summary["skipped"][:50])
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title="ESKD classifier import")
		message = _("ESKD classifier import failed, see Error Log")
	if user:
		frappe.publish_realtime("msgprint", message, user=user)
	return message


def parse(content):
	reader = csv.DictReader(io.StringIO(content), delimiter=";")
	columns = set(reader.fieldnames or [])
	missing = REQUIRED_COLUMNS - columns
	if missing:
		frappe.throw(_("CSV is missing columns: {0}").format(", ".join(sorted(missing))))
	return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


def import_rows(rows):
	existing = {
		d.name: d
		for d in frappe.get_all(
			DOCTYPE,
			fields=["name", "title", "title_source", "original_title", "original_title_source", "title_ru"],
			limit_page_length=0,
		)
	}
	known = set(existing)
	created, updated, skipped, inserts = 0, 0, [], []
	timestamp, user = now(), frappe.session.user

	for row in sorted(rows, key=lambda r: (len(r["code"]), r["code"])):
		code = row["code"]
		if not CODE_RE.match(code):
			skipped.append(_("{0}: invalid code").format(code))
			continue
		parent = parent_of(code)
		if parent and parent not in known:
			skipped.append(_("{0}: parent {1} not found").format(code, parent))
			continue
		if not row["title"]:
			skipped.append(_("{0}: empty title").format(code))
			continue

		source = TITLE_SOURCES.get(row.get("title_source"), "")
		values = {
			"original_title": row["title"],
			"original_title_source": source,
			"title_ru": row.get("title_ru") or None,
		}
		known.add(code)

		node = existing.get(code)
		if node is None:
			inserts.append(
				(
					code,
					code,
					row["title"],
					source,
					values["original_title"],
					source,
					values["title_ru"],
					level_of(code),
					parent,
					parent,
					cint(len(code) < 6),
					cint(row.get("is_active", 1) or 0),
					row.get("notes") or None,
					timestamp,
					timestamp,
					user,
					user,
				)
			)
			created += 1
			continue

		overridden = node.original_title and node.title != node.original_title
		if not overridden:
			values["title"] = row["title"]
			values["title_source"] = source
		if any((node.get(k) or None) != (v or None) for k, v in values.items()):
			frappe.db.set_value(DOCTYPE, code, values, update_modified=False)
			updated += 1
			if updated % COMMIT_EVERY == 0:
				frappe.db.commit()  # nosemgrep

	frappe.db.bulk_insert(
		DOCTYPE,
		[
			"name",
			"code",
			"title",
			"title_source",
			"original_title",
			"original_title_source",
			"title_ru",
			"level",
			"parent_eskd_classifier",
			"old_parent",
			"is_group",
			"is_active",
			"notes",
			"creation",
			"modified",
			"owner",
			"modified_by",
		],
		inserts,
		chunk_size=COMMIT_EVERY,
	)
	frappe.db.commit()  # nosemgrep

	if inserts:
		rebuild_tree(DOCTYPE)
		frappe.db.commit()  # nosemgrep

	return {"created": created, "updated": updated, "skipped": skipped}
