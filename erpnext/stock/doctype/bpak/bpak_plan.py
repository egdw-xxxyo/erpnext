from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.selling.doctype.sales_order.variant_selection import (
	get_editable_order,
	get_selected_variant,
	search_variants,
)

SNAPSHOT_FIELDS = ("item_code", "item_name", "configuration_summary", "component_snapshot")


def check_picker_permission(bpak):
	if not bpak:
		frappe.has_permission("BpAK", "create", throw=True)
		return
	doc = frappe.get_doc("BpAK", bpak, check_permission="write")
	if not doc.docstatus.is_draft():
		frappe.throw(_("Select variants in a draft BpAK."))


@frappe.whitelist(methods=["POST"])
def find_packing_variants(
	template: str | None = None,
	values: str | dict | None = None,
	start: int = 0,
	extra_attributes: str | list[str] | None = None,
	bpak: str | None = None,
):
	check_picker_permission(bpak)
	return search_variants(template, values, start, extra_attributes)


@frappe.whitelist(methods=["POST"])
def prepare_packing_variant(item_code: str, bpak: str | None = None):
	check_picker_permission(bpak)
	return get_selected_variant(item_code)


def variant_snapshot(row):
	return {field: row.get(field) for field in SNAPSHOT_FIELDS}


def validate_packing_variants(doc):
	selections = doc.get("selected_variants") or []
	if not selections and not any(row.selected_variant for row in doc.planned_items):
		return
	previous = doc.get_doc_before_save()
	saved = {row.item_code: row for row in previous.selected_variants} if previous else {}
	if doc.sales_order and any(row.item_code not in saved for row in selections):
		order = frappe.get_doc("Sales Order", doc.sales_order, check_permission="read")
		for row in order.selected_variants:
			saved.setdefault(row.item_code, row)
	quantities = defaultdict(lambda: defaultdict(float))
	for item in doc.planned_items:
		if item.selected_variant:
			quantities[item.selected_variant][item.item_code] += stock_quantity(item)
	seen = set()
	for row in selections:
		if row.item_code in seen:
			frappe.throw(_("Each variant can only be selected once."))
		seen.add(row.item_code)
		snapshot = (
			variant_snapshot(saved[row.item_code])
			if row.item_code in saved
			else get_selected_variant(row.item_code)
		)
		row.update(snapshot)
		parts = frappe.parse_json(row.component_snapshot) or []
		codes = {part["item_code"] for part in parts} if row.packing_mode == "Components" else {row.item_code}
		planned = quantities[row.item_code]
		if (
			flt(row.qty) <= 0
			or not codes
			or codes != set(planned)
			or any(qty < row.qty for qty in planned.values())
		):
			frappe.throw(
				_("Complete the planned items for variant {0} and its quantity.").format(row.item_code)
			)
	if set(quantities) - seen:
		frappe.throw(_("The selected variant for a planned item is missing."))


def stock_quantity(row):
	from erpnext.stock.get_item_details import get_conversion_factor

	stock_uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
	if not row.uom or row.uom == stock_uom:
		return flt(row.qty)
	factor = get_conversion_factor(row.item_code, row.uom).get("conversion_factor")
	if not factor:
		frappe.throw(_("Set the UOM conversion for item {0}.").format(row.item_code))
	return flt(flt(row.qty) * flt(factor), 6)


def get_linked_bpak(name, order_name=None, *, for_update=False):
	doc = frappe.get_doc("BpAK", name, for_update=for_update, check_permission="read")
	if doc.docstatus.is_cancelled():
		frappe.throw(_("BpAK {0} is cancelled").format(name))
	if doc.sales_order and doc.sales_order != order_name:
		frappe.throw(_("BpAK {0} already belongs to Sales Order {1}.").format(name, doc.sales_order))
	return doc


@frappe.whitelist(methods=["POST"])
def get_order_import(bpaks: str | list[str], sales_order: str | None = None):
	get_editable_order(sales_order)
	bpaks = frappe.parse_json(bpaks)
	if not isinstance(bpaks, list) or not bpaks or not all(isinstance(name, str) and name for name in bpaks):
		frappe.throw(_("Please select at least one BpAK"))
	rows = {}
	variants = {}
	for name in dict.fromkeys(bpaks):
		doc = get_linked_bpak(name, sales_order)
		for variant in doc.selected_variants:
			data = {**variant_snapshot(variant), "packing_mode": variant.packing_mode}
			entry = variants.setdefault(variant.item_code, {**data, "qty": 0, "source_bpak": doc.name})
			if any(
				data[field] != entry[field]
				for field in ("packing_mode", "configuration_summary", "component_snapshot")
			):
				frappe.throw(
					_("The selected BpAKs have different plans for variant {0}.").format(variant.item_code)
				)
			entry["qty"] += variant.qty
		for item in doc.planned_items:
			key = (item.selected_variant or "", item.item_code)
			if key not in rows:
				master = frappe.get_cached_value(
					"Item",
					item.item_code,
					["stock_uom", "is_sales_item", "disabled", "has_variants"],
					as_dict=True,
				)
				rows[key] = {
					"selected_variant": key[0],
					"item_code": item.item_code,
					"item_name": item.item_name,
					"uom": master.stock_uom,
					"qty": 0,
					"sellable": bool(
						master.is_sales_item and not master.disabled and not master.has_variants
					),
				}
			rows[key]["qty"] = flt(rows[key]["qty"] + stock_quantity(item), 6)

	configured = defaultdict(list)
	for variant, code in rows:
		if variant:
			configured[code].append((variant, code))
	for code, keys in configured.items():
		if len(keys) == 1 and (loose := rows.pop(("", code), None)):
			rows[keys[0]]["qty"] = flt(rows[keys[0]]["qty"] + loose["qty"], 6)
	return {"items": list(rows.values()), "variants": list(variants.values())}
