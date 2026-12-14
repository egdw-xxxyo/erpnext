# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""ESKD specification (ГОСТ 2.106) built from a BOM.

`get_eskd_spec` is the single source for both the dialog and the PDF and never writes to
the BOM: rows are expanded, assigned a section, merged, sorted and numbered on every call.
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.technical_documentation.item_eskd import KIND_PART, group_value

SECTION_ORDER = (
	"Documentation",
	"Complexes",
	"Assembly Units",
	"Parts",
	"Standard Products",
	"Other Products",
	"Materials",
	"Kits",
)
NUMBERED = {"Complexes", "Assembly Units", "Parts", "Standard Products", "Other Products", "Materials"}
DESIGNATION_SECTIONS = {"Complexes", "Assembly Units", "Parts"}
DO_NOT_PRINT = "Do Not Print"
NO_SECTION = "Without Section"
PURCHASED_SECTIONS = ("Standard Products", "Other Products", "Materials", "Kits", DO_NOT_PRINT)
PRODUCT_SECTIONS = ("Documentation", "Assembly Units", "Kits")
STANDARD_CATEGORIES = (
	"Interstate (GOST)",
	"National (DSTU)",
	"Industry (GSTU, SOU, OST)",
	"Enterprise (STP)",
	"Foreign (ISO, DIN, EN, IEC)",
)
MATERIAL_KINDS = (
	"Ferrous Metals",
	"Magnetoelectric and Ferrite Materials",
	"Non-Ferrous Metals",
	"Cables and Wires",
	"Plastics",
	"Paper and Textile Materials",
	"Timber",
	"Rubber and Leather Materials",
	"Mineral, Ceramic and Glass Materials",
	"Varnishes, Paints and Chemicals",
	"Other Materials",
)
SORT_HINTS = {
	"Complexes": "by designation: prefix → code → number",
	"Assembly Units": "by designation: prefix → code → number",
	"Parts": "by designation: prefix → code → number",
	"Standard Products": "standard category → purpose → name → standard → size",
	"Other Products": "purpose → name → size",
	"Materials": "material kind → name → size",
	"Documentation": "in the order of the Documentation table",
	"Kits": "Documentation table rows first, then items",
}
ITEM_FIELDS = (
	"name",
	"item_name",
	"stock_uom",
	"item_group",
	"eskd_kind",
	"eskd_designation",
	"eskd_spec",
	"specification_code",
	"eskd_title",
	"spec_title",
	"spec_group_title",
	"std_designation",
	"std_category",
	"eskd_spec_section",
)


def natural_key(value):
	return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", value or "")]


# ---------------------------------------------------------------- BOM validation (6.5)


def allowed_sections(item):
	if item.eskd_designation:
		return (item.eskd_spec_section,)
	if item.eskd_spec:
		return PRODUCT_SECTIONS
	return PURCHASED_SECTIONS


def validate_bom(doc, method=None):
	codes = {row.item_code for row in doc.items if row.item_code}
	items = {
		d.name: d for d in frappe.get_all("Item", filters={"name": ("in", list(codes))}, fields=ITEM_FIELDS)
	}
	for row in doc.items:
		item = items.get(row.item_code)
		if not item:
			continue
		row.eskd_designation = item.specification_code
		if not row.eskd_section:
			row.eskd_section = item.eskd_spec_section
		if item.eskd_kind and row.eskd_section:
			if item.eskd_designation and row.eskd_section != item.eskd_spec_section:
				frappe.throw(
					_("Row {0}: the section is set by the type in the designation register").format(row.idx)
				)
			if row.eskd_section not in allowed_sections(item):
				frappe.throw(
					_("Row {0}: section «{1}» is not allowed for item {2}").format(
						row.idx, _(row.eskd_section), row.item_code
					)
				)
		row.eskd_section_manual = cint(bool(row.eskd_section) and row.eskd_section != item.eskd_spec_section)


# ---------------------------------------------------------------- propagation (6.3)


def propagate_item(doc, method=None):
	"""Carry a changed Шифр or section into every BOM row of this item, submitted BOMs included."""
	if not (doc.has_value_changed("specification_code") or doc.has_value_changed("eskd_spec_section")):
		return
	bom_item = frappe.qb.DocType("BOM Item")
	(
		frappe.qb.update(bom_item)
		.set(bom_item.eskd_designation, doc.specification_code)
		.where(bom_item.item_code == doc.name)
		.where(bom_item.parenttype == "BOM")
	).run()
	(
		frappe.qb.update(bom_item)
		.set(bom_item.eskd_section, doc.eskd_spec_section)
		.where(bom_item.item_code == doc.name)
		.where(bom_item.parenttype == "BOM")
		.where(bom_item.eskd_section_manual == 0)
	).run()


ITEM_GROUP_FIELDS = (
	"eskd_default_kind",
	"eskd_spec_section",
	"eskd_purpose",
	"eskd_material_kind",
	"eskd_not_in_spec",
)


def propagate_item_group(doc, method=None):
	"""Item Group ESKD defaults changed: recompute the section of items in this group and below."""
	if doc.is_new() or not any(doc.has_value_changed(f) for f in ITEM_GROUP_FIELDS):
		return
	frappe.enqueue(
		"erpnext.technical_documentation.bom_eskd.recompute_group_items",
		queue="long",
		item_group=doc.name,
		enqueue_after_commit=True,
	)


def recompute_group_items(item_group):
	from erpnext.technical_documentation.item_eskd import spec_section

	lft, rgt = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"])
	groups = frappe.get_all("Item Group", filters={"lft": (">=", lft), "rgt": ("<=", rgt)}, pluck="name")
	for name in frappe.get_all(
		"Item",
		filters={"item_group": ("in", groups), "eskd_kind": ("is", "set")},
		pluck="name",
	):
		item = frappe.get_doc("Item", name)
		section = spec_section(item)
		if section != item.eskd_spec_section:
			item.db_set("eskd_spec_section", section, update_modified=False)
			bom_item = frappe.qb.DocType("BOM Item")
			(
				frappe.qb.update(bom_item)
				.set(bom_item.eskd_section, section)
				.where(bom_item.item_code == name)
				.where(bom_item.eskd_section_manual == 0)
			).run()
	frappe.db.commit()  # nosemgrep


# ---------------------------------------------------------------- specification (6.6)


class SpecBuilder:
	def __init__(self, bom):
		self.bom = frappe.get_doc("BOM", bom)
		self.bom.check_permission("read")
		self.warnings = []
		self.items = {}
		self.group_cache = {}

	def warn(self, message, row=None):
		self.warnings.append({"message": message, "bom_row": row})
		return message

	# -- expansion

	def expand(self, rows, factor, chain, top_idx=None):
		lines = []
		for row in rows:
			idx = top_idx or row.idx
			qty = flt(row.qty) * factor
			if cint(row.get("eskd_expand")) or cint(row.get("is_phantom_item")):
				if row.item_code in chain:
					frappe.throw(_("Cycle in BOM expansion: {0}").format(" → ".join([*chain, row.item_code])))
				sub_bom = row.bom_no or frappe.db.get_value("Item", row.item_code, "default_bom")
				if not sub_bom:
					self.warn(_("{0}: no default BOM to expand").format(row.item_code), idx)
				else:
					sub = frappe.get_doc("BOM", sub_bom)
					lines += self.expand(
						sub.items, qty / (flt(sub.quantity) or 1), [*chain, row.item_code], idx
					)
					continue
			lines.append(
				frappe._dict(
					item_code=row.item_code,
					qty=qty,
					uom=row.uom or row.stock_uom,
					section=row.get("eskd_section") if not top_idx else None,
					manual=cint(row.get("eskd_section_manual")) if not top_idx else 0,
					note=row.get("spec_note") if not top_idx else None,
					bom_row=idx,
				)
			)
		return lines

	def load_items(self, lines):
		codes = list({line.item_code for line in lines})
		for item in frappe.get_all("Item", filters={"name": ("in", codes)}, fields=ITEM_FIELDS):
			self.items[item.name] = item
		designations = [i.eskd_designation for i in self.items.values() if i.eskd_designation]
		self.designations = {
			d.name: d
			for d in frappe.get_all(
				"ESKD Designation",
				filters={"name": ("in", designations)},
				fields=["name", "status", "drawing_format", "item_type"],
			)
		}

	def group(self, item_group, fieldname):
		key = (item_group, fieldname)
		if key not in self.group_cache:
			value = group_value(item_group, fieldname)
			if fieldname == "eskd_purpose" and not value:
				value = self.top_group(item_group)
			self.group_cache[key] = value
		return self.group_cache[key]

	def top_group(self, item_group):
		lft, rgt = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"]) or (None, None)
		if lft is None:
			return item_group
		ancestors = frappe.get_all(
			"Item Group",
			filters={"lft": ("<=", lft), "rgt": (">=", rgt), "parent_item_group": ("is", "set")},
			order_by="lft asc",
			pluck="name",
			limit=1,
		)
		return ancestors[0] if ancestors else item_group

	# -- rows

	def build_rows(self, lines):
		documents = {d.designation for d in self.bom.get("eskd_documents") or []}
		merged = {}
		for line in lines:
			item = self.items.get(line.item_code)
			if not item:
				continue
			section = line.section or item.eskd_spec_section
			if section == DO_NOT_PRINT:
				continue
			if item.eskd_spec and section == "Documentation":
				if item.specification_code not in documents:
					self.warn(
						_("{0} is not listed in the «Documentation» section").format(
							item.specification_code or item.name
						),
						line.bom_row,
					)
				continue

			section = section or NO_SECTION
			designation = item.specification_code if (item.eskd_designation or item.eskd_spec) else None
			key = (section, designation or item.name)
			row = merged.get(key)
			if row:
				row.qty += line.qty
				row.bom_rows.append(line.bom_row)
				if row.uom != line.uom:
					row.warnings.append(
						self.warn(_("{0}: different units of measure").format(item.name), line.bom_row)
					)
				continue
			merged[key] = self.make_row(item, line, section, designation)
		return list(merged.values())

	def make_row(self, item, line, section, designation):
		row = frappe._dict(
			section=section,
			item_code=item.name,
			designation=designation if section in DESIGNATION_SECTIONS | {"Kits"} else "",
			title=item.spec_title or item.eskd_title or item.item_name,
			group_title=item.spec_group_title,
			qty=line.qty,
			uom=line.uom,
			note=line.note or "",
			format="",
			position=None,
			warnings=[],
			bom_rows=[line.bom_row],
			sort=None,
		)
		w = row.warnings
		d = self.designations.get(item.eskd_designation)
		if section in DESIGNATION_SECTIONS and d:
			row.format = d.drawing_format or ""
		if section == NO_SECTION:
			w.append(self.warn(_("{0}: no section").format(item.name), line.bom_row))
		if item.eskd_kind == KIND_PART and not item.eskd_designation:
			w.append(
				self.warn(_("{0}: part or assembly without designation").format(item.name), line.bom_row)
			)
		if d and d.status == "Annulled":
			w.append(self.warn(_("{0}: designation is annulled").format(d.name), line.bom_row))
		if line.manual:
			w.append(
				self.warn(
					_("{0}: section changed manually, from group: {1}").format(
						item.name, _(item.eskd_spec_section or "—")
					),
					line.bom_row,
				)
			)
		row.sort = self.sort_key(row, item)
		return row

	def sort_key(self, row, item):
		size = natural_key(item.spec_title if item.spec_group_title else "")
		name = natural_key(item.spec_group_title or row.title)
		if row.section in DESIGNATION_SECTIONS:
			parts = (row.designation or "").split(".")
			return (0, [natural_key(p) for p in parts])
		if row.section == "Standard Products":
			if not item.std_designation:
				row.warnings.append(
					self.warn(
						_("{0}: standard product without a standard").format(item.name), row.bom_rows[0]
					)
				)
				return (1, name)
			category = (
				STANDARD_CATEGORIES.index(item.std_category)
				if item.std_category in STANDARD_CATEGORIES
				else 99
			)
			purpose = self.group(item.item_group, "eskd_purpose") or ""
			return (0, category, purpose.lower(), name, natural_key(item.std_designation), size)
		if row.section == "Other Products":
			purpose = self.group(item.item_group, "eskd_purpose") or ""
			return (0, purpose.lower(), name, size)
		if row.section == "Materials":
			kind = self.group(item.item_group, "eskd_material_kind")
			if kind not in MATERIAL_KINDS:
				row.warnings.append(
					self.warn(_("{0}: material without material kind").format(item.name), row.bom_rows[0])
				)
				return (1, name, size)
			return (0, MATERIAL_KINDS.index(kind), name, size)
		return (0, name, size)

	# -- assembly

	def build(self):
		lines = self.expand(self.bom.items, 1, [self.bom.item])
		self.load_items(lines)
		rows = self.build_rows(lines)

		by_section = {}
		for row in rows:
			by_section.setdefault(row.section, []).append(row)

		documents = self.bom.get("eskd_documents") or []
		sections, position = [], 0
		for section in (*SECTION_ORDER, NO_SECTION):
			doc_rows = [
				frappe._dict(
					section=section,
					designation=d.designation,
					title=d.title,
					format=d.format or "",
					qty=flt(d.qty) or 1,
					uom="",
					note="",
					group_title=None,
					position=None,
					warnings=[],
					bom_rows=[],
				)
				for d in documents
				if d.spec_section == section
			]
			item_rows = sorted(by_section.get(section, []), key=lambda r: r.sort)
			if section in NUMBERED:
				for row in item_rows:
					position += 1
					row.position = position
			all_rows = doc_rows + item_rows
			if all_rows:
				for row in all_rows:
					row.pop("sort", None)
				sections.append(
					{
						"section": section,
						"title": _(section),
						"sort_hint": _(SORT_HINTS.get(section, "")),
						"rows": all_rows,
					}
				)

		return {
			"sections": sections,
			"warnings": self.warnings,
			"header": self.header(),
			"positions": position,
		}

	def header(self):
		item = frappe.db.get_value(
			"Item",
			self.bom.item,
			[
				"name",
				"item_name",
				"eskd_designation",
				"eskd_spec",
				"specification_code",
				"eskd_title",
				"spec_title",
			],
			as_dict=True,
		)
		designation, organization = "", ""
		if item.eskd_designation:
			designation = f"{item.specification_code}С"
			organization = frappe.db.get_value("ESKD Designation", item.eskd_designation, "company")
		elif item.eskd_spec:
			designation = item.specification_code or ""
			organization = frappe.db.get_value("Product Modification", item.eskd_spec, "company")
		else:
			self.warn(_("The BOM item has no ESKD designation or modification"))
		return {
			"bom": self.bom.name,
			"item_code": item.name,
			"designation": designation,
			"title": item.spec_title or item.eskd_title or item.item_name,
			"organization": organization or self.bom.company,
		}


@frappe.whitelist()
def get_eskd_spec(bom: str):
	return SpecBuilder(bom).build()
