# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document

PREFIX_RE = re.compile(r"^[А-ЯІЇЄҐ]{2,6}$")


class ESKDPrefix(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		company: DF.Link
		is_default: DF.Check
		note: DF.SmallText | None
		prefix: DF.Data
		status: DF.Literal["Active", "Inactive"]
	# end: auto-generated types

	def autoname(self):
		self.prefix = (self.prefix or "").strip()
		owner = frappe.db.get_value("ESKD Prefix", self.prefix, "company")
		if owner:
			frappe.throw(_("Prefix {0} already belongs to company {1}").format(self.prefix, owner))
		self.name = self.prefix

	def validate(self):
		self.prefix = (self.prefix or "").strip()
		if not PREFIX_RE.match(self.prefix):
			frappe.throw(_("Prefix must be 2 to 6 uppercase Cyrillic letters, without dots or spaces"))
		if self.is_default and self.status != "Active":
			frappe.throw(_("An inactive prefix cannot be the default"))
		self.validate_company_change()
		self.validate_single_default()

	def before_rename(self, old, new, merge=False):
		new = (new or "").strip()
		if merge:
			frappe.throw(_("Prefixes cannot be merged"))
		if not PREFIX_RE.match(new):
			frappe.throw(_("Prefix must be 2 to 6 uppercase Cyrillic letters, without dots or spaces"))
		if frappe.db.exists("ESKD Designation", {"prefix": old}):
			frappe.throw(
				_(
					"Prefix {0} already has designations — it cannot be renamed, their codes start with it"
				).format(old)
			)

	def validate_company_change(self):
		if self.is_new() or not self.has_value_changed("company"):
			return
		if frappe.db.exists("ESKD Designation", {"prefix": self.name}):
			frappe.throw(
				_("Prefix {0} already has designations — the company cannot be changed").format(self.name)
			)

	def validate_single_default(self):
		if not self.is_default:
			return
		other = frappe.db.get_value(
			"ESKD Prefix",
			{"company": self.company, "is_default": 1, "name": ("!=", self.name)},
			"name",
		)
		if other:
			frappe.throw(_("Company {0} already has the default prefix {1}").format(self.company, other))
