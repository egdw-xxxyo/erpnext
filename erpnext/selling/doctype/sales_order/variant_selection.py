from collections import defaultdict
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.query_builder.functions import Cast_
from frappe.utils import cstr, flt, getdate
from pypika.terms import Case

from erpnext.stock.get_item_details import get_item_prices_for_stock_uom

ORDER = "Sales Order"
PAGE_SIZE = 8
TEMPLATE_FILTERS = {
	"has_variants": 1,
	"variant_based_on": "Item Attribute",
	"disabled": 0,
	"available_for_sales_selection": 1,
}


def get_template(name, *, active=True):
	template = frappe.get_doc("Item", name, check_permission="read")
	if active and not all(template.get(field) == value for field, value in TEMPLATE_FILTERS.items()):
		frappe.throw(_("Select an item template available for sales selection."))
	return template


def get_attribute_definitions(names, *, include_options=True):
	if not names:
		return {}
	definitions = {}
	for attr in frappe.get_all(
		"Item Attribute",
		filters={"name": ["in", list(names)]},
		fields=[
			"name",
			"attribute_name",
			"numeric_values",
			"is_boolean",
			"from_range",
			"to_range",
			"increment",
			"disabled",
		],
	):
		definitions[attr.name] = frappe._dict(
			attribute=attr.name,
			label=attr.attribute_name,
			kind="number" if attr.numeric_values else "check" if attr.is_boolean else "select",
			min=attr.from_range,
			max=attr.to_range,
			step=attr.increment,
			disabled=attr.disabled,
			options=[],
		)
	if not include_options:
		return definitions
	for row in frappe.get_all(
		"Item Attribute Value",
		filters={
			"parent": ["in", list(names)],
			"parenttype": "Item Attribute",
			"parentfield": "item_attribute_values",
		},
		fields=["parent", "attribute_value"],
		order_by="idx asc",
	):
		if row.parent in definitions:
			definitions[row.parent].options.append(row.attribute_value)
	return definitions


def get_template_attributes(template):
	names = list(dict.fromkeys(row.attribute for row in template.attributes))
	definitions = get_attribute_definitions(names)
	return {
		name: definitions[name] for name in names if name in definitions and not definitions[name].disabled
	}


def get_selection_attributes(template=None, extra=()):
	attributes = get_template_attributes(template) if template else {}
	definitions = get_attribute_definitions(set(extra) - attributes.keys())
	attributes.update(
		(name, definitions[name]) for name in extra if name in definitions and not definitions[name].disabled
	)
	return attributes


def number(value):
	try:
		result = Decimal(value)
		if result.is_finite() and (not result or -12 <= result.adjusted() < 18):
			return result.normalize() if result else Decimal(0)
	except (InvalidOperation, TypeError, ValueError):
		pass
	return None


def is_existing_value(attribute, value):
	if attribute.kind != "number":
		return value in attribute.options
	current = number(value)
	minimum = number(cstr(attribute.min))
	maximum = number(cstr(attribute.max))
	step = number(cstr(attribute.step))
	return (
		None not in (current, minimum, maximum, step)
		and step > 0
		and minimum <= current <= maximum
		and (current - minimum) % step == 0
	)


def normalize_filters(values, attributes):
	values = frappe.parse_json(values) or {}
	if not isinstance(values, dict) or set(values) - attributes.keys():
		frappe.throw(_("Select active item attributes for the search."))
	filters = {}
	for name, value in values.items():
		value = cstr(value).strip()
		if not value:
			continue
		attribute = attributes[name]
		if attribute.kind == "number":
			numeric = number(value)
			if numeric is None:
				frappe.throw(_("Enter a valid number for {0}.").format(attribute.label))
			value = format(numeric, "f")
		elif len(value) > 140:
			frappe.throw(_("Enter a value of up to 140 characters for {0}.").format(attribute.label))
		filters[name] = value
	return filters


def variant_values(item):
	return {
		row.attribute: row.attribute_value for row in item.attributes if row.attribute_value not in (None, "")
	}


def get_editable_order(sales_order, *, allow_submitted=False):
	if not sales_order:
		frappe.has_permission(ORDER, "create", throw=True)
		return None
	order = frappe.get_doc(ORDER, sales_order, check_permission="write")
	if allow_submitted and order.docstatus.is_submitted():
		order.check_permission("create")
		if not order.can_update_sales_items():
			frappe.throw(_("Items cannot be updated on this Sales Order."))
	elif not order.docstatus.is_draft():
		frappe.throw(_("Variant selection is available on draft Sales Orders."))
	return order


def get_linked_components(values, variant, *, for_sale=False):
	if not values:
		return []
	linked = {
		(row.parent, row.attribute_value): row.linked_item
		for row in frappe.get_all(
			"Item Attribute Value",
			filters={
				"parent": ["in", list(values)],
				"parenttype": "Item Attribute",
				"parentfield": "item_attribute_values",
				"attribute_value": ["in", list(values.values())],
				"linked_item": ["is", "set"],
			},
			fields=["parent", "attribute_value", "linked_item"],
		)
	}
	components = list(
		dict.fromkeys(linked[pair] for pair in values.items() if pair in linked and linked[pair] != variant)
	)
	if not components:
		return []
	filters = {"name": ["in", components], "disabled": 0, "has_variants": 0}
	if for_sale:
		filters["is_sales_item"] = 1
	available = {
		row.name: row
		for row in frappe.get_list(
			"Item", filters=filters, fields=["name", "item_name", "stock_uom"], page_length=0
		)
	}
	if len(available) != len(components):
		frappe.throw(_("Some components linked to this variant are unavailable."))
	return [
		{
			"item_code": name,
			"item_name": available[name].item_name,
			"stock_uom": available[name].stock_uom,
		}
		for name in components
	]


def get_selected_variant(item_code, *, for_sale=False):
	item = frappe.get_doc("Item", item_code, check_permission="read")
	if not item.variant_of or item.disabled or not item.is_sales_item or item.has_variants:
		frappe.throw(_("Select an active sellable item variant."))
	values = variant_values(item)
	return {
		"item_code": item.name,
		"item_name": item.item_name,
		"configuration_summary": "\n".join(f"{name}: {value}" for name, value in values.items()),
		"component_snapshot": frappe.as_json(get_linked_components(values, item.name, for_sale=for_sale)),
	}


@frappe.whitelist(methods=["POST"])
def prepare_selected_variant(item_code: str, sales_order: str | None = None):
	get_editable_order(sales_order, allow_submitted=True)
	return get_selected_variant(item_code, for_sale=True)


@frappe.whitelist(methods=["GET"])
def get_assembly_materials(sales_order: str):
	order = frappe.get_doc(ORDER, sales_order, check_permission="read")
	selected = {row.item_code for row in order.get("selected_variants", []) if row.component_snapshot}
	order_items = {
		row.name: row.item_code
		for row in order.items
		if row.selected_variant == row.item_code and row.item_code in selected
	}
	if not order_items:
		return {}
	work_orders = {
		row.name: order_items[row.sales_order_item]
		for row in frappe.get_all(
			"Work Order",
			filters={
				"sales_order": order.name,
				"sales_order_item": ["in", list(order_items)],
				"docstatus": 1,
			},
			fields=["name", "sales_order_item"],
		)
	}
	if not work_orders:
		return {}
	materials = {}
	for row in frappe.get_all(
		"Work Order Item",
		filters={
			"parent": ["in", list(work_orders)],
			"parenttype": "Work Order",
			"parentfield": "required_items",
		},
		fields=["parent", "item_code", "item_name", "stock_uom", "required_qty", "consumed_qty"],
	):
		variant = work_orders[row.parent]
		entry = materials.setdefault(variant, {}).setdefault(
			row.item_code,
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"stock_uom": row.stock_uom,
				"required_qty": 0,
				"consumed_qty": 0,
			},
		)
		entry["required_qty"] += flt(row.required_qty)
		entry["consumed_qty"] += flt(row.consumed_qty)
	return {variant: list(rows.values()) for variant, rows in materials.items()}


def validate_selected_variants(doc, method=None):
	previous = doc.flags.get("before_item_update") or doc.get_doc_before_save()
	old_selections = {row.name: row for row in previous.get("selected_variants", [])} if previous else {}
	old_lines = defaultdict(list)
	for row in previous.get("items", []) if previous else []:
		if row.get("selected_variant"):
			old_lines[row.selected_variant].append(row)

	selected = {}
	imported_finished = set()
	lines = defaultdict(list)
	for row in doc.get("selected_variants") or []:
		if row.item_code in selected:
			frappe.throw(_("Each variant can only be selected once."))
		selected[row.item_code] = row
		old = old_selections.get(row.name)
		if old and old.item_code == row.item_code:
			row.item_name = old.item_name
			row.configuration_summary = old.configuration_summary
			row.component_snapshot = old.get("component_snapshot")
			row.source_bpak = old.get("source_bpak")
		else:
			if row.source_bpak:
				from erpnext.stock.doctype.bpak.bpak_plan import get_linked_bpak, variant_snapshot

				if row.source_bpak not in {link.bpak for link in doc.bpaks}:
					frappe.throw(_("Attach the BpAK before importing its selected variants."))
				bpak = get_linked_bpak(row.source_bpak, doc.name)
				variant = next(
					(entry for entry in bpak.selected_variants if entry.item_code == row.item_code), None
				)
				if not variant:
					frappe.throw(_("Variant {0} is missing from its BpAK.").format(row.item_code))
				data = variant_snapshot(variant)
				if variant.packing_mode == "Finished Item":
					imported_finished.add(row.item_code)
			else:
				data = get_selected_variant(row.item_code, for_sale=True)
			row.item_name = data["item_name"]
			row.configuration_summary = data["configuration_summary"]
			row.component_snapshot = data["component_snapshot"]

	for row in doc.get("items") or []:
		variant = row.get("selected_variant")
		if not variant:
			continue
		if variant not in selected:
			frappe.throw(_("The selected variant for an order item is missing."))
		lines[variant].append(row)

	for code, selection in selected.items():
		rows = lines[code]
		item_codes = {row.item_code for row in rows}
		components = {part["item_code"] for part in frappe.parse_json(selection.component_snapshot or "[]")}
		previous_codes = {row.item_code for row in old_lines[code]}

		# Preserve orders that used the finished variant itself as the sales line.
		if item_codes == {code} and (not components or previous_codes == {code} or code in imported_finished):
			continue

		# Older component selections predate stored component snapshots.
		if not selection.component_snapshot and item_codes == previous_codes:
			continue

		if not components or item_codes != components or len(rows) != len(components):
			frappe.throw(_("Select all linked components for variant {0}.").format(code))


def sync_updated_variants(order, previous, added_variants):
	linked = {row.selected_variant for row in order.items if row.selected_variant}
	removed = {row.selected_variant for row in previous.get("items", []) if row.selected_variant} - linked
	if not order.selected_variants and not added_variants:
		return
	previous_rows = {row.name: row for row in previous.get("items", [])}
	for row in list(order.selected_variants):
		if row.item_code in removed:
			order.remove(row)
		elif row.configuration_qty:
			items = [item for item in order.items if item.selected_variant == row.item_code]
			original = [item for item in previous_rows.values() if item.selected_variant == row.item_code]
			if not items or {item.name for item in items} != {item.name for item in original}:
				continue
			deltas = {flt(item.stock_qty - previous_rows[item.name].stock_qty, 6) for item in items}
			if len(deltas) == 1:
				delta = deltas.pop()
				if delta.is_integer() and row.configuration_qty + delta > 0:
					row.configuration_qty += int(delta)
	selected = {row.item_code for row in order.selected_variants}
	for item_code in added_variants:
		if item_code not in selected:
			order.append("selected_variants", {"item_code": item_code})
	validate_selected_variants(order)


@frappe.whitelist(methods=["POST"])
def find_variants(
	template: str | None = None,
	values: str | dict | None = None,
	sales_order: str | None = None,
	start: int = 0,
	extra_attributes: str | list[str] | None = None,
	price_list: str | None = None,
	transaction_date: str | None = None,
):
	if order := get_editable_order(sales_order, allow_submitted=True):
		price_list = price_list or order.selling_price_list
		transaction_date = transaction_date or order.transaction_date
	return search_variants(template, values, start, extra_attributes, price_list, transaction_date)


def search_variants(template, values, start, extra_attributes, price_list=None, transaction_date=None):
	extra = frappe.parse_json(extra_attributes) or []
	if not isinstance(extra, list) or not all(isinstance(name, str) for name in extra):
		frappe.throw(_("Select active item attributes for the search."))
	attributes = get_selection_attributes(get_template(template) if template else None, extra)
	if isinstance(values := frappe.parse_json(values), dict):
		# A definition can be removed or disabled while an order is in draft.
		values = {key: val for key, val in values.items() if key in attributes}
	filters = normalize_filters(values, attributes)
	result = {
		"attributes": list(attributes.values()),
		"values": filters,
		"items": [],
		"next_start": None,
		"has_more": False,
	}
	if not template and not filters:
		return result

	start = max(start, 0)
	item = frappe.qb.DocType("Item")
	row = frappe.qb.DocType("Item Variant Attribute")
	query = frappe.qb.get_query(
		"Item",
		fields=["name", "item_name", "item_group", "stock_uom", "variant_of"],
		filters={
			"variant_of": ["is", "set"] if filters else template,
			"disabled": 0,
			"is_sales_item": 1,
			"has_variants": 0,
		},
		order_by="item_name asc, name asc",
		ignore_permissions=False,
		limit=PAGE_SIZE + 1,
		offset=start,
	)
	for name, value in filters.items():
		value_condition = row.attribute_value == value
		if attributes[name].kind == "number":
			numeric = Case().when((row.attribute == name) & (row.attribute_value != ""), row.attribute_value)
			value_condition = Cast_(numeric, "decimal(30,12)") == number(value)
		matching = (
			frappe.qb.from_(row)
			.select(row.parent)
			.where(
				(row.parenttype == "Item")
				& (row.parentfield == "attributes")
				& (row.attribute == name)
				& value_condition
			)
		)
		query = query.where(item.name.isin(matching))
	items = query.run(as_dict=True)
	page = items[:PAGE_SIZE]
	if page:
		add_result_details(page, attributes, price_list, transaction_date)
	result["items"] = page
	if len(items) > PAGE_SIZE:
		result["next_start"] = start + PAGE_SIZE
		result["has_more"] = True
	return result


def add_result_details(page, attributes, price_list, transaction_date):
	by_name = {entry.name: entry for entry in page}
	for entry in page:
		entry.attributes = []
	rows = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", list(by_name)], "parenttype": "Item", "parentfield": "attributes"},
		fields=["parent", "attribute", "attribute_value"],
		order_by="idx asc",
	)
	definitions = attributes | get_attribute_definitions(
		{row.attribute for row in rows} - attributes.keys(), include_options=False
	)
	for value in rows:
		definition = definitions.get(value.attribute)
		by_name[value.parent].attributes.append(
			{
				"attribute": value.attribute,
				"label": definition.label if definition else value.attribute,
				"value": value.attribute_value,
				"kind": definition.kind if definition else None,
			}
		)
	templates = {
		row.name: row
		for row in frappe.get_list(
			"Item",
			filters={"name": ["in", list({entry.variant_of for entry in page})]},
			fields=["name", "item_name", "stock_uom"],
			page_length=0,
		)
	}
	price_list = price_list or frappe.db.get_single_value("Selling Settings", "selling_price_list")
	currency = None
	if price_list:
		currency = frappe.db.get_value(
			"Price List", {"name": price_list, "selling": 1, "enabled": 1}, "currency"
		)
	if currency and not frappe.has_permission("Price List", "read", price_list):
		currency = None
	prices = (
		get_item_prices_for_stock_uom(
			{"price_list": price_list, "transaction_date": getdate(transaction_date), "batch_no": ""},
			list(by_name.keys() | templates.keys()),
		)
		if currency
		else {}
	)
	for entry in page:
		template = templates.get(entry.variant_of)
		entry.template_name = template.item_name if template else None
		price = prices.get(entry.name)
		if not price and template and entry.stock_uom == template.stock_uom:
			price = prices.get(template.name)
		entry.price = {"amount": price.price_list_rate, "currency": currency} if price else None
