import re

import frappe
from frappe import _

NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def value_of(batch_no, attribute):
	return frappe.db.get_value(
		"Batch Attribute",
		{"parent": batch_no, "parenttype": "Batch", "attribute": attribute},
		"attribute_value",
	)


def product_value(unit, attribute):
	item_code = frappe.db.get_value("Work Order", unit.work_order, "production_item")
	return frappe.db.get_value(
		"Item Variant Attribute", {"parent": item_code, "attribute": attribute}, "attribute_value"
	)


def _numbers(value):
	return [float(found.replace(",", ".")) for found in NUMBER.findall(value or "")]


def same(left, right):
	if (left or "").strip().casefold() == (right or "").strip().casefold():
		return True
	return bool(_numbers(left)) and _numbers(left) == _numbers(right)


def check_match(component, unit, attribute):
	batch_no = component.get("batch_no")
	needed = batch_no and product_value(unit, attribute)
	found = needed and value_of(batch_no, attribute)
	if found and not same(found, needed):
		frappe.throw(
			_("Batch {0}: {1} is {2}, this item needs {3}").format(batch_no, _(attribute), found, needed)
		)
	return {}


def as_rows(values):
	return [
		{"attribute": attribute, "attribute_value": str(value).strip()}
		for attribute, value in values.items()
		if value not in (None, "") and str(value).strip()
	]
