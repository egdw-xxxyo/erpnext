# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""Load the ЄСКД dictionary (ОК 012-93) from a `;`-separated CSV into `ESKD Dictionary Entry`.

The dictionary is a read-only reference: rows are written straight to the table. The working
classifier (`ESKD Classifier`) is filled by hand and is never touched by an import.
Columns: `code`, `title` (Ukrainian), optional `notes`.
"""

import csv
import io

import frappe
from frappe import _
from frappe.utils import now

from erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier import (
	CODE_RE,
	level_of,
	parent_of,
)

DICTIONARY = "ESKD Dictionary Entry"
IMPORT_ROLES = ("System Manager", "Technical Documentation Manager")
REQUIRED_COLUMNS = {"code", "title"}
COMMIT_EVERY = 2000


@frappe.whitelist()
def import_dictionary(file_url: str):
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
		message = _("ESKD dictionary imported: {0} created, {1} updated, {2} skipped").format(
			summary["created"], summary["updated"], len(summary["skipped"])
		)
		if summary["skipped"]:
			message += "<br>" + "<br>".join(frappe.utils.escape_html(s) for s in summary["skipped"][:50])
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title="ESKD dictionary import")
		message = _("ESKD dictionary import failed, see Error Log")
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
		d.name: d for d in frappe.get_all(DICTIONARY, fields=["name", "title", "notes"], limit_page_length=0)
	}
	created, updated, skipped, inserts = 0, 0, [], []
	timestamp, user = now(), frappe.session.user

	for row in sorted(rows, key=lambda r: (len(r["code"]), r["code"])):
		code = row["code"]
		if not CODE_RE.match(code):
			skipped.append(_("{0}: invalid code").format(code))
			continue
		if not row["title"]:
			skipped.append(_("{0}: empty title").format(code))
			continue
		notes = row.get("notes") or None

		node = existing.get(code)
		if node is None:
			inserts.append(
				(
					code,
					code,
					row["title"],
					level_of(code),
					parent_of(code),
					int(len(code) < 6),
					notes,
					timestamp,
					timestamp,
					user,
					user,
				)
			)
			existing[code] = frappe._dict(name=code, title=row["title"], notes=notes)
			created += 1
		elif node.title != row["title"] or (node.notes or None) != notes:
			frappe.db.set_value(
				DICTIONARY, code, {"title": row["title"], "notes": notes}, update_modified=False
			)
			updated += 1
			if updated % COMMIT_EVERY == 0:
				frappe.db.commit()  # nosemgrep

	frappe.db.bulk_insert(
		DICTIONARY,
		[
			"name",
			"code",
			"title",
			"level",
			"parent_code",
			"is_group",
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
	return {"created": created, "updated": updated, "skipped": skipped}
