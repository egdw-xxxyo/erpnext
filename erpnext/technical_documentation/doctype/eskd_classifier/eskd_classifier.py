# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.nestedset import NestedSet, rebuild_tree

DOCTYPE = "ESKD Classifier"
CODE_RE = re.compile(r"^\d{2,6}$")
LEVELS = {2: "Class", 3: "Subclass", 4: "Group", 5: "Subgroup", 6: "Kind"}
DIGITS = "0123456789"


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
		code_part: DF.Data | None
		company_titles: DF.Table[ESKDClassifierCompanyTitle]
		free_code: DF.Literal[None]
		is_active: DF.Check
		is_group: DF.Check
		level: DF.Literal["", "Class", "Subclass", "Group", "Subgroup", "Kind"]
		lft: DF.Int
		node_type: DF.Literal["Group", "Item"]
		notes: DF.SmallText | None
		old_parent: DF.Link | None
		parent_code: DF.Data | None
		parent_eskd_classifier: DF.Link | None
		rgt: DF.Int
		title: DF.Data
	# end: auto-generated types

	nsm_parent_field = "parent_eskd_classifier"

	def before_insert(self):
		if not self.code and self.code_part:
			self.code = f"{self.parent_eskd_classifier or ''}{self.code_part.strip()}"

	def validate(self):
		self.code = (self.code or "").strip()
		if not CODE_RE.match(self.code):
			frappe.throw(_("Classifier code must be 2 to 6 digits"))

		if self.parent_eskd_classifier and not self.code.startswith(self.parent_eskd_classifier):
			frappe.throw(
				_("Code {0} does not belong to node {1}").format(self.code, self.parent_eskd_classifier)
			)
		self.level = level_of(self.code)
		if len(self.code) >= 6:
			self.node_type = "Item"
		self.node_type = self.node_type or "Group"
		self.is_group = cint(self.node_type == "Group")
		if (
			not self.is_group
			and not self.is_new()
			and frappe.db.exists(DOCTYPE, {"parent_eskd_classifier": self.name})
		):
			frappe.throw(_("Node {0} has child nodes and must stay a group").format(self.code))
		self.parent_eskd_classifier = parent_of(self.code)
		self.parent_code = self.parent_eskd_classifier
		self.code_part = self.code[len(self.parent_eskd_classifier or "") :]
		if self.parent_eskd_classifier and not frappe.db.exists(DOCTYPE, self.parent_eskd_classifier):
			frappe.throw(_("Create node {0} first").format(self.parent_eskd_classifier))

		self.validate_company_titles()

	def on_update(self):
		super().on_update()
		if cint(self.is_active):
			activate_ancestors(self.code)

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
def change_code(code, code_part):
	"""Give a node another own code; every node below it moves to the new prefix with it.

	Designations carry the classifier code in their number, so a branch that has any is locked."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	node = frappe.get_doc(DOCTYPE, code)
	parent = node.parent_eskd_classifier or ""
	code_part = (code_part or "").strip()
	if len(code_part) != len(code) - len(parent) or not code_part.isdigit():
		frappe.throw(_("Code of this node must have {0} digits").format(len(code) - len(parent)))

	new_code = f"{parent}{code_part}"
	if new_code == code:
		return code
	if frappe.db.exists(DOCTYPE, new_code):
		frappe.throw(_("Classifier node {0} already exists").format(new_code))

	branch = sorted(
		frappe.get_all(DOCTYPE, filters={"name": ("like", f"{code}%")}, pluck="name"), key=lambda n: (len(n), n)
	)
	used = frappe.db.get_value("ESKD Designation", {"classifier": ("in", branch)}, "name")
	if used:
		frappe.throw(
			_("Code {0} cannot be changed: designation {1} uses this branch").format(code, used),
			title=_("Not allowed"),
		)

	for old in branch:
		new = new_code + old[len(code) :]
		frappe.rename_doc(DOCTYPE, old, new, force=True, ignore_permissions=True)
		new_parent = parent_of(new)
		frappe.db.set_value(
			DOCTYPE,
			new,
			{"parent_code": new_parent, "code_part": new[len(new_parent or "") :]},
			update_modified=False,
		)

	rebuild_tree(DOCTYPE)
	return new_code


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
			| classifier.name.isin(matched_by_company)
		)
		.orderby(classifier.name)
		.limit(cint(page_len))
		.offset(cint(start))
	)
	for field, value in (filters or {}).items():
		query = query.where(classifier[field] == value)
	return query.run()


@frappe.whitelist()
def get_free_codes(parent=""):
	"""Codes still free on the level below `parent` (two digits for a top-level class), so the
	next number can be picked from what is left."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	if parent and not CODE_RE.match(parent):
		frappe.throw(_("Classifier code must be 2 to 6 digits"))
	if parent and len(parent) >= 6:
		return []
	taken = set(
		frappe.get_all(
			DOCTYPE,
			filters={"parent_eskd_classifier": parent}
			if parent
			else {"parent_eskd_classifier": ("is", "not set")},
			pluck="name",
		)
	)
	candidates = [f"{parent}{digit}" for digit in DIGITS] if parent else [f"{n:02d}" for n in range(100)]
	free = [code for code in candidates if code not in taken]
	return [{"code": code} for code in free]


def _dictionary_titles(codes):
	if not codes:
		return {}
	return dict(
		frappe.get_all(
			"ESKD Dictionary Entry", filters={"name": ("in", codes)}, fields=["name", "title"], as_list=True
		)
	)


@frappe.whitelist()
def get_copy_plan(code):
	"""What copying a dictionary entry into the classifier needs: its missing parents, top down,
	each with the title the dictionary has for it."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	if not CODE_RE.match(code or ""):
		frappe.throw(_("Classifier code must be 2 to 6 digits"))
	chain = [code[:n] for n in range(2, len(code))]
	present = set(frappe.get_all(DOCTYPE, filters={"name": ("in", chain)}, pluck="name")) if chain else set()
	missing = [c for c in chain if c not in present]
	titles = _dictionary_titles(missing)
	return {
		"exists": bool(frappe.db.exists(DOCTYPE, code)),
		"missing": [{"code": c, "title": titles.get(c) or c} for c in missing],
	}


@frappe.whitelist()
def create_missing_parents(code):
	"""Create, top down, the groups above `code` that the classifier does not have yet."""
	frappe.has_permission(DOCTYPE, "create", throw=True)
	created = []
	for node in get_copy_plan(code)["missing"]:
		frappe.get_doc(
			{"doctype": DOCTYPE, "code": node["code"], "title": node["title"], "node_type": "Group"}
		).insert()
		created.append(node["code"])
	return created
