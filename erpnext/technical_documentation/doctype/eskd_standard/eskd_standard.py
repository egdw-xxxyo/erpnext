# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document

CATEGORY_BY_PREFIX = (
	("ГОСТ", "Interstate (GOST)"),
	("ДСТУ", "National (DSTU)"),
	("ГСТУ", "Industry (GSTU, SOU, OST)"),
	("СОУ", "Industry (GSTU, SOU, OST)"),
	("ОСТ", "Industry (GSTU, SOU, OST)"),
	("СТП", "Enterprise (STP)"),
	("ISO", "Foreign (ISO, DIN, EN, IEC)"),
	("DIN", "Foreign (ISO, DIN, EN, IEC)"),
	("EN", "Foreign (ISO, DIN, EN, IEC)"),
	("IEC", "Foreign (ISO, DIN, EN, IEC)"),
)


def normalize_designation(value):
	value = " ".join((value or "").upper().split())
	return re.sub(r"([^\W\d_])(\d)", r"\1 \2", value)


def guess_category(designation):
	for prefix, category in CATEGORY_BY_PREFIX:
		if designation.startswith(prefix):
			return category


class ESKDStandard(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		category: DF.Literal[
			"",
			"Interstate (GOST)",
			"National (DSTU)",
			"Industry (GSTU, SOU, OST)",
			"Enterprise (STP)",
			"Foreign (ISO, DIN, EN, IEC)",
		]
		designation: DF.Data
		enabled: DF.Check
		title: DF.Data | None
	# end: auto-generated types

	def autoname(self):
		self.designation = normalize_designation(self.designation)
		if frappe.db.exists("ESKD Standard", self.designation):
			frappe.throw(_("Standard {0} already exists").format(self.designation))
		self.name = self.designation

	def before_validate(self):
		self.designation = normalize_designation(self.designation)
		if not self.category:
			self.category = guess_category(self.designation)


@frappe.whitelist()
def suggest_category(designation: str):
	return guess_category(normalize_designation(designation))
