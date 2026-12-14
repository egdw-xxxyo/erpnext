# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Read-only reference of the ЄСКД classifier (ОК 012-93) as imported from a file.

It is a dictionary only: nothing links to it. The working classifier is `ESKD Classifier`,
filled by hand; a dictionary entry is copied into it when someone needs that code.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

DOCTYPE = "ESKD Dictionary Entry"
CLASSIFIER = "ESKD Classifier"
PAGE = 100


class ESKDDictionaryEntry(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		code: DF.Data
		is_group: DF.Check
		level: DF.Literal["", "Class", "Subclass", "Group", "Subgroup", "Kind"]
		notes: DF.SmallText | None
		parent_code: DF.Data | None
		title: DF.Data
	# end: auto-generated types

	def validate(self):
		frappe.throw(_("The ESKD dictionary is read-only"))


@frappe.whitelist()
def get_entries(parent="", txt="", start=0):
	"""A page of the dictionary: the children of `parent`, or a search over code and title.

	`added` marks codes that already exist in the working classifier."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	entry = frappe.qb.DocType(DOCTYPE)
	query = (
		frappe.qb.from_(entry)
		.select(entry.name.as_("code"), entry.title, entry.level, entry.is_group)
		.orderby(entry.name)
		.limit(PAGE + 1)
		.offset(cint(start))
	)
	txt = (txt or "").strip()
	if txt:
		query = query.where(entry.name.like(f"{txt}%") | entry.title.like(f"%{txt}%"))
	elif parent:
		query = query.where(entry.parent_code == parent)
	else:
		query = query.where(entry.parent_code.isnull() | (entry.parent_code == ""))

	rows = query.run(as_dict=True)
	more = len(rows) > PAGE
	rows = rows[:PAGE]
	added = set(
		frappe.get_all(CLASSIFIER, filters={"name": ("in", [r.code for r in rows])}, pluck="name")
		if rows
		else []
	)
	for row in rows:
		row["added"] = int(row.code in added)
	return {"rows": rows, "more": more}
