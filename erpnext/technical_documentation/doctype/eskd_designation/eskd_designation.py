# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_link_to_form

DOCTYPE = "ESKD Designation"
CHILD_DOCTYPE = "ESKD Designation Item"
PART_KIND = "Part or Assembly Unit"
PART_CLASSES = {"71", "72", "73", "74", "75", "76"}
ANNUL_ROLES = ("System Manager", "Technical Documentation Manager")
ITEM_FIELDS = {"designation": "specification_code", "title": "eskd_title", "item_type": "eskd_item_type"}
EDIT_ROLES = ("System Manager", "Technical Documentation Manager", "Technical Documentation Editor")

PART_KINDS = {"Part Drawing": "", "Part Electronic Model": "МД"}
ASSEMBLY_KINDS = {
	"Assembly Drawing": "СБ",
	"Assembly Electronic Model": "МС",
	"General Arrangement Drawing": "ВО",
	"Overall Dimension Drawing": "ГЧ",
	"Installation Drawing": "МЧ",
	"Wiring Installation Drawing": "МЭ",
	"Theoretical Drawing": "ТЧ",
	"Packaging Drawing": "УЧ",
	"Scheme": None,
}


def allowed_doc_kinds(item_type):
	kinds = dict(PART_KINDS) if item_type == "Part" else dict(ASSEMBLY_KINDS)
	kinds["Other"] = None
	return kinds


def file_extension(file_url):
	name = (file_url or "").rsplit("/", 1)[-1]
	return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def make_designation(prefix, classifier, reg_no):
	return f"{prefix}.{classifier}.{cint(reg_no):03d}"


def default_item_type(classifier):
	return "Part" if (classifier or "")[:2] in PART_CLASSES else "Assembly Unit"


def linked_items(designation):
	return frappe.get_all("Item", filters={"eskd_designation": designation}, pluck="name")


class ESKDDesignation(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.technical_documentation.doctype.eskd_designation_item.eskd_designation_item import (
			ESKDDesignationItem,
		)
		from erpnext.technical_documentation.doctype.eskd_drawing.eskd_drawing import ESKDDrawing

		classifier: DF.Link
		company: DF.Link | None
		designation: DF.Data | None
		drawing_format: DF.Literal["", "A4", "A3", "A2", "A1"]
		drawings: DF.Table[ESKDDrawing]
		items: DF.Table[ESKDDesignationItem]
		item_type: DF.Literal["", "Complex", "Assembly Unit", "Part", "Kit"]
		notes: DF.SmallText | None
		prefix: DF.Link
		reg_no: DF.Int
		status: DF.Literal["Valid", "Annulled"]
		title: DF.Data
	# end: auto-generated types

	def autoname(self):
		self.designation = make_designation(self.prefix, self.classifier, self.reg_no)
		self.name = self.designation

	def validate(self):
		self.validate_number_change()
		self.validate_classifier()
		self.validate_prefix()
		if not 1 <= cint(self.reg_no) <= 999:
			frappe.throw(_("Registration number must be from 001 to 999"))
		self.designation = make_designation(self.prefix, self.classifier, self.reg_no)
		self.validate_unique()
		self.validate_item_type()
		self.validate_drawings()
		self.validate_items()

	def validate_items(self):
		seen = set()
		for row in self.items:
			if row.item in seen:
				frappe.throw(_("Row {0}: item {1} is listed twice").format(row.idx, row.item))
			seen.add(row.item)

	def validate_number_change(self):
		if self.is_new() or self.flags.renumbering:
			return
		if any(self.has_value_changed(f) for f in ("prefix", "classifier", "reg_no")):
			frappe.throw(_("Use «Change Number» to change the prefix, code or number"))

	def validate_classifier(self):
		if not (self.is_new() or self.has_value_changed("classifier")):
			return
		level, is_active = frappe.db.get_value("ESKD Classifier", self.classifier, ["level", "is_active"])
		if level != "Kind" or not is_active:
			frappe.throw(_("Select an active classifier kind (6 digits)"))
		if self.classifier[2] == "0" and not self.flags.historical:
			frappe.throw(
				_("Code {0}: the zero subclass is reserved for documents, not products").format(
					self.classifier
				)
			)

	def validate_prefix(self):
		status, company = frappe.db.get_value("ESKD Prefix", self.prefix, ["status", "company"])
		if status != "Active" and (self.is_new() or self.has_value_changed("prefix")):
			frappe.throw(_("Prefix {0} is disabled").format(self.prefix))
		self.company = company

	def validate_unique(self):
		if not self.is_new() and self.designation == self.name:
			return
		title = frappe.db.get_value(DOCTYPE, self.designation, "title")
		if title is not None:
			frappe.throw(
				_("{0} already exists: {1}").format(get_link_to_form(DOCTYPE, self.designation), title)
			)

	def validate_item_type(self):
		if self.flags.historical:
			return
		eskd_class = self.classifier[:2]
		if self.item_type == "Part" and eskd_class not in PART_CLASSES:
			frappe.throw(_("Class {0} is not for parts").format(eskd_class))
		if self.item_type != "Part" and eskd_class in PART_CLASSES:
			frappe.throw(_("Classes 71–76 are for parts only"))

	def validate_drawings(self):
		kinds = allowed_doc_kinds(self.item_type)
		seen = set()
		for row in self.drawings:
			if row.doc_kind not in kinds:
				frappe.throw(
					_("Row {0}: «{1}» is not a document kind for {2}").format(
						row.idx, _(row.doc_kind), _(self.item_type)
					)
				)
			if row.doc_kind == "Scheme" and not row.scheme_code:
				frappe.throw(_("Row {0}: select the scheme code").format(row.idx))
			if not row.uploaded_on:
				row.uploaded_by = frappe.session.user
				row.uploaded_on = frappe.utils.now_datetime()
			row.doc_designation = self.doc_designation(row)
			key = (row.doc_designation, file_extension(row.file), cint(row.revision))
			if row.doc_designation and key in seen:
				frappe.throw(
					_("Row {0}: {1} revision {2} is already attached").format(
						row.idx, row.doc_designation, row.revision
					)
				)
			seen.add(key)

	def doc_designation(self, row):
		if row.doc_kind == "Other":
			return None
		if row.doc_kind == "Scheme":
			seq = f".{cint(row.doc_seq)}" if cint(row.doc_seq) else ""
			return f"{self.designation}{row.scheme_code}{seq}"
		return f"{self.designation}{allowed_doc_kinds(self.item_type).get(row.doc_kind) or ''}"

	def on_update(self):
		self.sync_item_links()
		changed = {
			target: _(self.get(source)) if source == "item_type" else self.get(source)
			for source, target in ITEM_FIELDS.items()
			if self.has_value_changed(source)
		}
		if not changed or self.is_new():
			return
		for item in linked_items(self.name):
			frappe.db.set_value("Item", item, changed)


def _save_item(item, designation):
	doc = frappe.get_doc("Item", item)
	doc.eskd_designation = designation
	if designation:
		doc.eskd_kind = PART_KIND
	doc.flags.from_designation = True
	doc.save(ignore_permissions=True)


def sync_item_links(self):
	"""The Items table is the editable view of Item.eskd_designation."""
	if self.flags.from_item:
		return
	wanted = {row.item for row in self.items if row.item}
	have = set(linked_items(self.name))
	for item in wanted - have:
		_save_item(item, self.name)
	for item in have - wanted:
		_save_item(item, None)
	if wanted:
		frappe.db.delete(
			CHILD_DOCTYPE, {"item": ("in", list(wanted)), "parenttype": DOCTYPE, "parent": ("!=", self.name)}
		)


ESKDDesignation.sync_item_links = sync_item_links


@frappe.whitelist()
def change_number(name: str, prefix: str, classifier: str, reg_no: int):
	"""Re-number a designation that no item uses yet: the record is renamed to the new designation."""
	frappe.only_for(EDIT_ROLES)
	items = linked_items(name)
	if items:
		frappe.throw(
			_("The designation is already selected in items {0}: the number cannot be changed").format(
				", ".join(items)
			)
		)
	new_name = make_designation(prefix, classifier, reg_no)
	if new_name != name:
		if frappe.db.exists(DOCTYPE, new_name):
			frappe.throw(_("{0} already exists").format(get_link_to_form(DOCTYPE, new_name)))
		frappe.rename_doc(DOCTYPE, name, new_name, force=True)
	doc = frappe.get_doc(DOCTYPE, new_name)
	doc.update({"prefix": prefix, "classifier": classifier, "reg_no": cint(reg_no)})
	doc.flags.renumbering = True
	doc.save()
	return doc.name


@frappe.whitelist()
def annul(name: str):
	frappe.only_for(ANNUL_ROLES)
	items = linked_items(name)
	if items:
		frappe.throw(_("Remove the designation from items first: {0}").format(", ".join(items)))
	doc = frappe.get_doc(DOCTYPE, name)
	doc.db_set("status", "Annulled")
	return doc.status


@frappe.whitelist()
def get_reg_no_hint(prefix: str, classifier: str):
	used = sorted(
		frappe.get_all(DOCTYPE, filters={"prefix": prefix, "classifier": classifier}, pluck="reg_no")
	)
	return {
		"next_free": (used[-1] + 1) if used else 1,
		"used": _compress(used),
		"existing": frappe.get_all(
			DOCTYPE,
			filters={"prefix": prefix, "classifier": classifier},
			fields=["name", "reg_no", "title", "status"],
			order_by="reg_no asc",
		),
	}


def _compress(numbers):
	ranges, start, prev = [], None, None
	for n in numbers:
		if start is None:
			start = prev = n
		elif n == prev + 1:
			prev = n
		else:
			ranges.append((start, prev))
			start = prev = n
	if start is not None:
		ranges.append((start, prev))
	return ", ".join(f"{a:03d}" if a == b else f"{a:03d}–{b:03d}" for a, b in ranges)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def designation_query(doctype, txt, searchfield, start, page_len, filters):
	designation = frappe.qb.DocType(DOCTYPE)
	item = frappe.qb.DocType("Item")
	like = f"%{txt}%"
	item_count = (
		frappe.qb.from_(item)
		.select(frappe.query_builder.functions.Count("*"))
		.where(item.eskd_designation == designation.name)
	)
	rows = (
		frappe.qb.from_(designation)
		.select(designation.name, designation.title, designation.company, item_count.as_("items"))
		.where(designation.status == "Valid")
		.where(designation.name.like(like) | designation.title.like(like))
		.orderby(designation.name)
		.limit(cint(page_len))
		.offset(cint(start))
	).run()
	return [(name, title, _("{0} · items: {1}").format(company, n)) for name, title, company, n in rows]


@frappe.whitelist()
def get_item_summary(designations):
	"""Linked Item codes per designation, for the list view column."""
	import json

	if isinstance(designations, str):
		designations = json.loads(designations)
	if not designations:
		return {}
	frappe.has_permission(DOCTYPE, "read", throw=True)
	summary = {name: [] for name in designations}
	for row in frappe.get_all(
		"Item",
		filters={"eskd_designation": ("in", designations)},
		fields=["name", "eskd_designation"],
		order_by="name",
	):
		summary[row.eskd_designation].append(row.name)
	return summary
