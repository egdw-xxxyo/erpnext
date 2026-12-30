from collections import defaultdict

import frappe
from frappe import _
from frappe.model import get_permitted_fields
from frappe.utils import flt

from erpnext.accounts.utils import get_currency_precision
from erpnext.selling.doctype.sales_order.fulfillment import (
	RELATED_DOCUMENTS,
	invoice_payments,
	production_progress,
	related_items,
	settled_orders,
)
from erpnext.selling.doctype.sales_order.production_route import eligible_for_completion
from erpnext.selling.doctype.sales_order.progress import attachment_progress, packing_percentage

SALES_ORDER = "Sales Order"
DOCUMENT_PAGE_SIZE = 20


@frappe.whitelist(methods=["GET"])
def get_packing_details(order: str) -> dict:
	sales_order = frappe.get_doc(SALES_ORDER, order, check_permission="read")
	field = sales_order.meta.get_field("attachment_tree_html")
	if (
		not field
		or field.hidden
		or field.permlevel not in (0, *sales_order.meta.get_permlevel_access("read"))
	):
		return {"restricted": True}
	sales_order.apply_fieldlevel_read_permissions()
	components = {}
	for variant in sales_order.get("selected_variants") or []:
		try:
			parts = frappe.parse_json(variant.get("component_snapshot"))
		except ValueError:
			continue
		if variant.item_code and isinstance(parts, list):
			components[variant.item_code] = parts
	return {"tree": attachment_progress(sales_order)["tree"], "assembly_components": components}


@frappe.whitelist(methods=["POST"])
def get_completed_orders(orders: list[str]) -> list[str]:
	if not orders or len(orders) > 100 or not frappe.has_permission(SALES_ORDER, "read"):
		return []
	visible = frappe.get_list(
		SALES_ORDER,
		filters={"name": ["in", orders], "docstatus": 1},
		fields=["name", "docstatus", "production_route_stage", "per_billed", "per_delivered"],
		limit=0,
	)
	return sorted(settled_orders([order.name for order in visible if eligible_for_completion(order)]))


@frappe.whitelist(methods=["GET"])
def get_related_documents(order: str, kind: str, start: int = 0) -> dict:
	frappe.get_doc(SALES_ORDER, order, check_permission="read")
	if kind not in RELATED_DOCUMENTS:
		frappe.throw(_("Invalid document type."))
	doctype, link_field = RELATED_DOCUMENTS[kind]
	if not frappe.has_permission(doctype, "read"):
		return {"restricted": True}
	item = frappe.qb.DocType(f"{doctype} Item")
	linked = related_items(doctype, link_field, [order]).select(item.parent).distinct().run(pluck=True)
	if not linked:
		return {"rows": []}
	fields = ["name", "posting_date", "status"]
	fields.extend(
		("grand_total", "outstanding_amount", "currency", "is_return")
		if kind == "billing"
		else ("total_qty",)
	)
	permitted = set(get_permitted_fields(doctype, permission_type="read"))
	start = max(start, 0)
	rows = frappe.get_list(
		doctype,
		filters={"name": ["in", linked], "docstatus": 1},
		fields=[field for field in fields if field in permitted],
		order_by="posting_date desc, name desc",
		start=start,
		page_length=DOCUMENT_PAGE_SIZE + 1,
	)
	page = rows[:DOCUMENT_PAGE_SIZE]
	if kind == "billing" and page:
		payments = invoice_payments([row.name for row in page if not row.get("is_return")])
		precision = get_currency_precision()
		for row in page:
			row.payments = payments.get(row.name, [])
			if row.get("is_return") or row.get("outstanding_amount") is None:
				continue
			outstanding = flt(row.outstanding_amount, precision)
			if outstanding <= 0:
				row.payment_status = "Paid"
			elif row.payments or (
				row.get("grand_total") is not None and outstanding < flt(row.grand_total, precision)
			):
				row.payment_status = "Partly Paid"
			else:
				row.payment_status = "Unpaid"
	return {
		"rows": page,
		"next_start": start + DOCUMENT_PAGE_SIZE if len(rows) > DOCUMENT_PAGE_SIZE else None,
	}


@frappe.whitelist(methods=["POST"])
def get_packing_summaries(orders: list[str] | str | None = None) -> dict:
	"""Return packing progress for a bounded batch of visible, readable orders."""
	return packing_summaries(readable_submitted_orders(orders))


@frappe.whitelist(methods=["POST"])
def get_progress_summaries(orders: list[str] | str | None = None) -> dict:
	readable = readable_submitted_orders(orders)
	return {"production": production_progress(readable), "packing": packing_summaries(readable)}


def readable_submitted_orders(orders):
	if isinstance(orders, str):
		try:
			orders = frappe.parse_json(orders)
		except ValueError:
			return []
	if (
		not isinstance(orders, list)
		or not orders
		or len(orders) > 100
		or not all(isinstance(name, str) for name in orders)
		or not frappe.has_permission(SALES_ORDER, "read")
	):
		return []

	return frappe.get_list(
		SALES_ORDER, filters={"name": ["in", orders], "docstatus": 1}, pluck="name", limit=0
	)


def packing_summaries(readable):
	if not readable:
		return {}

	meta = frappe.get_meta(SALES_ORDER)
	read_levels = {0, *meta.get_permlevel_access("read")}
	permitted = {field.fieldname for field in meta.get_table_fields() if field.permlevel in read_levels}
	item_fields = get_permitted_fields("Sales Order Item", parenttype=SALES_ORDER, permission_type="read")
	if "items" not in permitted or not {"item_code", "stock_qty"}.issubset(item_fields):
		return {}

	packages_by_order = defaultdict(set)
	for doctype, fieldname, link in (
		("Sales Order Package", "packages", "package"),
		("Sales Order Pallet", "pallets", "pallet"),
		("Sales Order BpAK", "bpaks", "bpak"),
	):
		if fieldname not in permitted:
			continue
		links = frappe.get_all(
			doctype,
			filters={"parent": ["in", readable], "parenttype": SALES_ORDER, "parentfield": fieldname},
			fields=["parent", link],
		)
		if link == "package":
			for row in links:
				if row.package:
					packages_by_order[row.parent].add(row.package)
			continue

		orders_by_link = defaultdict(set)
		for row in links:
			if row.get(link):
				orders_by_link[row[link]].add(row.parent)
		if orders_by_link:
			for package in frappe.get_all(
				"Package",
				filters={link: ["in", list(orders_by_link)], "docstatus": ["<", 2]},
				fields=["name", link],
			):
				for order in orders_by_link[package[link]]:
					packages_by_order[order].add(package.name)
	planned = defaultdict(lambda: defaultdict(float))
	for item in frappe.get_all(
		"Sales Order Item",
		filters={
			"parent": ["in", readable],
			"parenttype": SALES_ORDER,
			"parentfield": "items",
		},
		fields=["parent", "item_code", "stock_qty"],
	):
		if item.item_code and flt(item.stock_qty) > 0:
			planned[item.parent][item.item_code] += flt(item.stock_qty)

	attached = defaultdict(dict)
	package_names = set().union(*packages_by_order.values())
	if package_names:
		packed_names = frappe.get_all(
			"Package",
			filters={
				"name": ["in", list(package_names)],
				"docstatus": 1,
				"status": ["in", ["Packed", "Shipped"]],
			},
			pluck="name",
		)
		if packed_names:
			for item in frappe.get_all(
				"Package Item",
				filters={"parent": ["in", packed_names], "parenttype": "Package", "parentfield": "items"},
				fields=["parent", "item_code", {"SUM": "qty", "as": "qty"}],
				group_by="parent, item_code",
			):
				attached[item.parent][item.item_code] = flt(item.qty)

	result = {}
	for order, target in planned.items():
		quantities = defaultdict(float)
		for package in packages_by_order[order]:
			for code, qty in attached[package].items():
				quantities[code] += qty
		packed = sum(min(target[code], quantities[code]) for code in target)
		total = sum(target.values())
		result[order] = {
			"planned": total,
			"packed": packed,
			"percent": packing_percentage(total, packed),
		}
	return result


@frappe.whitelist()
def get_items(order: str) -> list[dict]:
	sales_order = frappe.get_doc(SALES_ORDER, order, check_permission="read")
	sales_order.apply_fieldlevel_read_permissions()
	items = sales_order.get("items") or []
	if not items:
		return []

	saved_configurations = {
		row.item_code: row.configuration_summary
		for row in sales_order.get("selected_variants") or []
		if row.get("item_code") and row.get("configuration_summary")
	}
	attributes = get_item_attributes({row.item_code for row in items if row.get("item_code")})

	result = []
	for item in items:
		summary = saved_configurations.get(item.get("selected_variant"))
		values = attributes.get(item.get("item_code"), [])
		if summary:
			values = []
			for line in summary.splitlines():
				label, _, value = line.partition(": ")
				if value:
					values.append({"label": label, "value": value})
		result.append(
			{
				**{
					field: item.get(field)
					for field in ("item_code", "item_name", "qty", "uom", "rate", "amount")
				},
				"attributes": values,
			}
		)
	return result


def get_item_attributes(item_codes):
	attributes = defaultdict(list)
	if not item_codes or not frappe.has_permission("Item", "read"):
		return attributes

	readable = frappe.get_list("Item", filters={"name": ["in", list(item_codes)]}, pluck="name", limit=0)
	fields = get_permitted_fields("Item Variant Attribute", parenttype="Item", permission_type="read")
	if not readable or not {"parent", "attribute", "attribute_value"}.issubset(fields):
		return attributes

	for row in frappe.get_list(
		"Item Variant Attribute",
		parent_doctype="Item",
		filters={"parent": ["in", readable], "parenttype": "Item", "parentfield": "attributes"},
		fields=["parent", "attribute", "attribute_value"],
		order_by="idx asc",
		limit=0,
	):
		if row.attribute_value not in (None, ""):
			attributes[row.parent].append({"label": row.attribute, "value": row.attribute_value})
	return attributes
