# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt

"""Test data for the «Специфікація ЄСКД» print: one assembly with every kind of row.

Idempotent: everything is looked up before it is created. Run from a System Manager
account on a test site: `erpnext.technical_documentation.demo.create_demo_spec_bom`.
"""

import frappe
from frappe import _

from erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier import activate_ancestors
from erpnext.technical_documentation.item_eskd import KIND_PART, KIND_PURCHASED

PREFIX = "УКРП"
DEMO_GROUPS = {
	"ESKD Demo Standard": "Standard Products",
	"ESKD Demo Other": "Other Products",
	"ESKD Demo Materials": "Materials",
}
DESIGNATIONS = (
	# classifier, number, type, title
	("301526", 1, "Assembly Unit", "Хвіст цифра"),
	("301526", 2, "Assembly Unit", "Рама з електронікою"),
	("741378", 1, "Part", "Основа"),
	("741378", 2, "Part", "Планка фіксуюча"),
	("741378", 3, "Part", "Кришка"),
)
# item code, name, group, designation (classifier, number) or None, group title, qty
ROWS = (
	("ESKD-DEMO-ASM-001", "Хвіст цифра", None, ("301526", 1), None, 1),
	("ESKD-DEMO-PART-001", "Основа", None, ("741378", 1), None, 1),
	("ESKD-DEMO-PART-002", "Планка фіксуюча", None, ("741378", 2), None, 2),
	("ESKD-DEMO-PART-003", "Кришка", None, ("741378", 3), None, 1),
	("ESKD-DEMO-SCREW-M3X10", "М3Х10", "ESKD Demo Standard", None, "Гвинт DIN912", 4),
	("ESKD-DEMO-SCREW-M3X16", "М3Х16", "ESKD Demo Standard", None, "Гвинт DIN912", 2),
	("ESKD-DEMO-NUT-M3", "Гайка DIN934 М3", "ESKD Demo Standard", None, None, 6),
	("ESKD-DEMO-BATT", "Акумулятор 6S2P", "ESKD Demo Other", None, None, 1),
	("ESKD-DEMO-PETG", "Пластик PETG", "ESKD Demo Materials", None, None, 0.05),
)
UOMS = {"ESKD-DEMO-PETG": "Kg"}
TOP_ITEM = ("ESKD-DEMO-TOP", "Рама з електронікою", ("301526", 2))


def _group(name, section):
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": name,
				"parent_item_group": "All Item Groups",
				"eskd_default_kind": KIND_PURCHASED,
				"eskd_spec_section": section,
			}
		).insert(ignore_permissions=True)


def _designation(company_prefix, classifier, number, item_type, title):
	name = f"{PREFIX}.{classifier}.{number:03d}"
	if frappe.db.exists("ESKD Designation", name):
		return name
	frappe.db.set_value("ESKD Classifier", classifier, "is_active", 1)
	activate_ancestors(classifier)
	frappe.get_doc(
		{
			"doctype": "ESKD Designation",
			"prefix": company_prefix,
			"classifier": classifier,
			"reg_no": number,
			"item_type": item_type,
			"title": title,
		}
	).insert(ignore_permissions=True)
	return name


def _item(code, name, group, designation=None, group_title=None):
	if frappe.db.exists("Item", code):
		return code
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_name": name,
			"item_group": group or "All Item Groups",
			"stock_uom": UOMS.get(code, "Nos"),
			"is_stock_item": 1,
			"eskd_kind": KIND_PART if designation else KIND_PURCHASED,
			"eskd_designation": designation,
			"spec_group_title": group_title,
		}
	)
	item.insert(ignore_permissions=True)
	return code


@frappe.whitelist()
def create_demo_spec_bom():
	frappe.only_for("System Manager")
	if not frappe.db.exists("ESKD Prefix", PREFIX):
		frappe.throw(_("ESKD Prefix {0} not found").format(PREFIX))
	company = frappe.db.get_value("ESKD Prefix", PREFIX, "company")

	for group, section in DEMO_GROUPS.items():
		_group(group, section)

	designations = {}
	for classifier, number, item_type, title in DESIGNATIONS:
		designations[(classifier, number)] = _designation(PREFIX, classifier, number, item_type, title)

	code, name, key = TOP_ITEM
	_item(code, name, None, designations[key])
	for row in ROWS:
		code_, name_, group, key_, group_title, _qty = row
		_item(code_, name_, group, designations[key_] if key_ else None, group_title)

	existing = frappe.db.get_value("BOM", {"item": TOP_ITEM[0], "docstatus": ("<", 2)}, "name")
	if existing:
		return existing

	bom = frappe.get_doc(
		{
			"doctype": "BOM",
			"item": TOP_ITEM[0],
			"company": company,
			"quantity": 1,
			"items": [
				{"item_code": row[0], "qty": row[5], "uom": UOMS.get(row[0], "Nos"), "rate": 1}
				for row in ROWS
			],
		}
	)
	bom.insert(ignore_permissions=True)
	bom.submit()
	return bom.name
