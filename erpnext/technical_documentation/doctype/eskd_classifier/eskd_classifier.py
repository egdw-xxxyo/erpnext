# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.nestedset import NestedSet

DOCTYPE = "ESKD Classifier"
CODE_RE = re.compile(r"^\d{2,6}$")
LEVELS = {2: "Class", 3: "Subclass", 4: "Group", 5: "Subgroup", 6: "Kind"}
MANUAL_TITLE = "Manual Title"


def level_of(code):
	return LEVELS.get(len(code))


def parent_of(code):
	return code[:-1] if len(code) > 2 else None


class ESKDClassifier(NestedSet):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.technical_documentation.doctype.eskd_classifier_company_title.eskd_classifier_company_title import (
			ESKDClassifierCompanyTitle,
		)

		code: DF.Data
		company_titles: DF.Table[ESKDClassifierCompanyTitle]
		is_active: DF.Check
		is_group: DF.Check
		level: DF.Literal["", "Class", "Subclass", "Group", "Subgroup", "Kind"]
		lft: DF.Int
		notes: DF.SmallText | None
		old_parent: DF.Link | None
		original_title: DF.Data | None
		original_title_source: DF.Literal["", "Manual Title", "Machine Translation", "Service Title"]
		parent_eskd_classifier: DF.Link | None
		rgt: DF.Int
		title: DF.Data
		title_ru: DF.Data | None
		title_source: DF.Literal["", "Manual Title", "Machine Translation", "Service Title"]
	# end: auto-generated types

	nsm_parent_field = "parent_eskd_classifier"

	def validate(self):
		self.code = (self.code or "").strip()
		if not CODE_RE.match(self.code):
			frappe.throw(_("Classifier code must be 2 to 6 digits"))

		self.level = level_of(self.code)
		self.is_group = cint(len(self.code) < 6)
		self.parent_eskd_classifier = parent_of(self.code)
		if self.parent_eskd_classifier and not frappe.db.exists(DOCTYPE, self.parent_eskd_classifier):
			frappe.throw(_("Create node {0} first").format(self.parent_eskd_classifier))

		self.set_title_source()
		self.validate_company_titles()

	def on_update(self):
		if cint(self.is_active):
			activate_ancestors(self.code)

	def set_title_source(self):
		if self.original_title and self.title == self.original_title:
			self.title_source = self.original_title_source
		elif self.is_new() or self.has_value_changed("title"):
			self.title_source = MANUAL_TITLE

	def validate_company_titles(self):
		seen = set()
		for row in self.company_titles:
			if row.company in seen:
				frappe.throw(_("Company {0} is listed more than once").format(row.company))
			seen.add(row.company)


def activate_ancestors(code):
	ancestors = [code[:n] for n in range(2, len(code))]
	if ancestors:
		frappe.db.set_value(DOCTYPE, {"name": ("in", ancestors), "is_active": 0}, "is_active", 1)
	return ancestors


@frappe.whitelist()
def activate_branch(code):
	frappe.has_permission(DOCTYPE, "write", throw=True)
	if not frappe.db.exists(DOCTYPE, code):
		frappe.throw(_("Classifier code {0} not found").format(code))
	activate_ancestors(code)
	table = frappe.qb.DocType(DOCTYPE)
	frappe.qb.update(table).set(table.is_active, 1).where(
		(table.name == code) | table.name.like(f"{code}%")
	).run()
	return [code[:n] for n in range(2, len(code))]


@frappe.whitelist()
def get_children(
	doctype=DOCTYPE, parent="", is_root=False, include_inactive=0, reveal="", show_inactive_in="", **filters
):
	"""Children of a node. Hidden inactive nodes still come back when they lie on the path
	to `reveal`, the code the user searched for."""
	if cint(is_root) or parent == DOCTYPE:
		parent = ""
	classifier = frappe.qb.DocType(DOCTYPE)
	query = (
		frappe.qb.from_(classifier)
		.select(
			classifier.name.as_("value"),
			classifier.title,
			classifier.is_group.as_("expandable"),
			classifier.is_active,
		)
		.orderby(classifier.name)
	)
	if parent:
		query = query.where(classifier.parent_eskd_classifier == parent)
	else:
		query = query.where(
			classifier.parent_eskd_classifier.isnull() | (classifier.parent_eskd_classifier == "")
		)
	if (parent or "~root") in set(filter(None, (show_inactive_in or "").split(","))):
		include_inactive = 1
	if not cint(include_inactive):
		path = [reveal[:n] for n in range(2, len(reveal or "") + 1)]
		condition = classifier.is_active == 1
		if path:
			condition = condition | classifier.name.isin(path)
		query = query.where(condition)
	frappe.has_permission(DOCTYPE, "read", throw=True)
	return query.run(as_dict=True)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def classifier_query(doctype, txt, searchfield, start, page_len, filters):
	classifier = frappe.qb.DocType(DOCTYPE)
	company_title = frappe.qb.DocType("ESKD Classifier Company Title")
	like = f"%{txt}%"

	matched_by_company = (
		frappe.qb.from_(company_title)
		.select(company_title.parent)
		.where(company_title.parenttype == DOCTYPE)
		.where(company_title.company_title.like(like))
	)
	query = (
		frappe.qb.from_(classifier)
		.select(classifier.name, classifier.title)
		.where(
			classifier.name.like(f"{txt}%")
			| classifier.title.like(like)
			| classifier.title_ru.like(like)
			| classifier.name.isin(matched_by_company)
		)
		.orderby(classifier.name)
		.limit(cint(page_len))
		.offset(cint(start))
	)
	for field, value in (filters or {}).items():
		query = query.where(classifier[field] == value)
	return query.run()
