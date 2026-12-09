# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""«Конструкторські дані» on Item: where the specification row of an item comes from.

`eskd_kind` decides the source: a part or assembly takes its designation from the ESKD
register, a finished product from its `Product Modification`, a purchased item from its
Item Group. Everything read-only on the tab is derived here on validate; an item with no
`eskd_kind` (not yet migrated) is left alone.
"""

import re

import frappe
from frappe import _

KIND_PART = "Part or Assembly Unit"
KIND_PRODUCT = "Finished Product"
KIND_PURCHASED = "Purchased, Standard, Material"

SECTION_BY_ITEM_TYPE = {
	"Complex": "Complexes",
	"Assembly Unit": "Assembly Units",
	"Part": "Parts",
	"Kit": "Kits",
}


def validate_item(doc, method=None):
	if not doc.get("eskd_kind") and doc.is_new():
		doc.eskd_kind = group_value(doc.item_group, "eskd_default_kind")
	if not doc.get("eskd_kind"):
		return

	if doc.eskd_kind != KIND_PART:
		doc.eskd_designation = None
	if doc.eskd_kind != KIND_PRODUCT:
		doc.eskd_spec = None

	set_derived_fields(doc)
	doc.spec_group_title = " ".join((doc.get("spec_group_title") or "").split()) or None
	warn(doc)


def set_derived_fields(doc):
	code = item_type = title = tu = None
	if doc.eskd_designation:
		designation = frappe.db.get_value(
			"ESKD Designation", doc.eskd_designation, ["name", "item_type", "title"], as_dict=True
		)
		code, title = designation.name, designation.title
		item_type = _(designation.item_type)
	elif doc.eskd_spec:
		spec = frappe.db.get_value(
			"Product Modification",
			doc.eskd_spec,
			["modification_code", "full_name", "product_type", "product_subtype", "technical_document"],
			as_dict=True,
		)
		code, title, tu = spec.modification_code, spec.full_name, spec.technical_document
		item_type = " · ".join(filter(None, (spec.product_type, spec.product_subtype)))

	doc.specification_code = code
	doc.eskd_item_type = item_type
	doc.eskd_title = title
	doc.eskd_tu = tu
	doc.eskd_spec_section = spec_section(doc)


def spec_section(doc):
	if doc.eskd_designation:
		item_type = frappe.db.get_value("ESKD Designation", doc.eskd_designation, "item_type")
		return SECTION_BY_ITEM_TYPE.get(item_type)
	if doc.eskd_spec:
		return "Documentation"
	if group_value(doc.item_group, "eskd_not_in_spec"):
		return "Do Not Print"
	return group_value(doc.item_group, "eskd_spec_section")


def group_value(item_group, fieldname):
	"""The nearest non-empty value of `fieldname` from the group up to the root."""
	if not item_group:
		return None
	lft, rgt = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"]) or (None, None)
	if lft is None:
		return None
	for value in frappe.get_all(
		"Item Group",
		filters={"lft": ("<=", lft), "rgt": (">=", rgt)},
		order_by="lft desc",
		pluck=fieldname,
	):
		if value:
			return value


def warn(doc):
	if doc.eskd_designation:
		others = frappe.get_all(
			"Item",
			filters={"eskd_designation": doc.eskd_designation, "name": ("!=", doc.name)},
			pluck="name",
		)
		if others:
			frappe.msgprint(_("This designation is also used in: {0}").format(", ".join(others)))
		if doc.is_purchase_item and doc.eskd_item_type == _("Part"):
			frappe.msgprint(_("Purchased item with a designation of an in-house part"))

	if not doc.eskd_spec_section:
		frappe.msgprint(_("No specification section: set it on the item group"))

	if doc.spec_group_title:
		similar = find_similar_group_title(doc.spec_group_title, doc.name)
		if similar:
			frappe.msgprint(_("A similar group title already exists: {0}").format(similar))


def _squash(value):
	return re.sub(r"\s+", "", value or "").lower()


def find_similar_group_title(title, item_name):
	key = _squash(title)
	for existing in frappe.get_all(
		"Item",
		filters={"spec_group_title": ("is", "set"), "name": ("!=", item_name)},
		pluck="spec_group_title",
		distinct=True,
	):
		if existing != title and _squash(existing) == key:
			return existing


@frappe.whitelist()
def get_group_titles(txt: str = ""):
	return frappe.get_all(
		"Item",
		filters={"spec_group_title": ("like", f"%{txt}%")},
		pluck="spec_group_title",
		distinct=True,
		order_by="spec_group_title asc",
		limit=50,
	)


@frappe.whitelist()
def get_default_kind(item_group: str):
	return group_value(item_group, "eskd_default_kind")


def sync_designation_rows(doc, method=None):
	"""Keep the Items table of ESKD Designation in step with Item.eskd_designation."""
	if doc.flags.from_designation:
		return
	designation = doc.get("eskd_designation") or ""
	frappe.db.delete(
		"ESKD Designation Item",
		{"item": doc.name, "parenttype": "ESKD Designation", "parent": ("!=", designation)},
	)
	if designation and not frappe.db.exists(
		"ESKD Designation Item", {"parent": designation, "item": doc.name}
	):
		count = frappe.db.count("ESKD Designation Item", {"parent": designation})
		frappe.get_doc(
			{
				"doctype": "ESKD Designation Item",
				"parent": designation,
				"parenttype": "ESKD Designation",
				"parentfield": "items",
				"idx": count + 1,
				"item": doc.name,
				"item_name": doc.item_name,
				"item_group": doc.item_group,
			}
		).db_insert()
