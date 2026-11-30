import frappe
from frappe import _
from frappe.utils import cint, comma_and

from erpnext.manufacturing.capacity import analyse, item_stock
from erpnext.manufacturing.report.bom_stock_analysis.bom_stock_analysis import get_manufacturer_records


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.bom:
		return [], []
	result = analyse(
		filters.bom,
		warehouse=filters.warehouse,
		reserves=filters.show_free_stock,
		include_rejected=filters.include_rejected,
		nested=filters.include_subassemblies,
		target=filters.qty_to_make,
	)
	cards = [*summary(result), *item_cards(filters, result)]
	if filters.to_order_only and result["target"]:
		return order_columns(), result["to_order"], None, None, cards
	return columns(result), data(result), None, None, cards


def order_columns():
	return [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 220},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 260},
		{"fieldname": "qty", "label": _("Qty to Order"), "fieldtype": "Float", "width": 140},
		{
			"fieldname": "stock_uom",
			"label": _("Unit of Measure"),
			"fieldtype": "Link",
			"options": "UOM",
			"width": 100,
		},
	]


def item_cards(filters, result):
	if not filters.check_item:
		return []
	stock = item_stock(
		filters.check_item,
		result["company"],
		warehouse=filters.warehouse,
		reserves=filters.show_free_stock,
		include_rejected=filters.include_rejected,
	)
	label = stock["item_name"] or stock["item_code"]
	return [
		*(
			[
				{
					"value": stock["here"],
					"label": _("{0} in {1}, {2}").format(label, filters.warehouse, stock["stock_uom"]),
					"datatype": "Float",
					"indicator": "Blue",
				}
			]
			if filters.warehouse
			else []
		),
		{
			"value": stock["total"],
			"label": _("{0} in all warehouses, {1}").format(label, stock["stock_uom"]),
			"datatype": "Float",
			"indicator": "Blue",
		},
	]


def _scope_columns(result, scope, labels):
	return [
		{"fieldname": f"{scope}_stock", "label": labels["stock"], "fieldtype": "Float", "width": 140},
		{"fieldname": f"{scope}_incoming", "label": _("In Purchasing"), "fieldtype": "Float", "width": 120},
		*(
			[{"fieldname": f"{scope}_extra", "label": labels["extra"], "fieldtype": "Int", "width": 140}]
			if result["nested"]
			else []
		),
		{"fieldname": f"{scope}_can_make", "label": labels["make"], "fieldtype": "Int", "width": 140},
	]


def _target_columns(result, scope):
	if not result["target"]:
		return []
	return [
		{
			"fieldname": f"{scope}_required",
			"label": _("Needed for {0}").format(result["target"]),
			"fieldtype": "Float",
			"width": 130,
		},
		*(
			[{"fieldname": f"{scope}_to_build", "label": _("To Build"), "fieldtype": "Float", "width": 110}]
			if result["nested"]
			else []
		),
		{"fieldname": f"{scope}_shortage", "label": _("Shortage"), "fieldtype": "Float", "width": 120},
		{"fieldname": f"{scope}_order_more", "label": _("Order More"), "fieldtype": "Float", "width": 130},
	]


def columns(result):
	primary = "here" if result["warehouse"] else "total"
	return [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 220},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "bom_qty", "label": _("Qty in BOM"), "fieldtype": "Float", "width": 120},
		{
			"fieldname": "stock_uom",
			"label": _("Unit of Measure"),
			"fieldtype": "Link",
			"options": "UOM",
			"width": 100,
		},
		*(
			_scope_columns(
				result,
				"here",
				{"stock": result["warehouse"], "extra": _("Can Build Here"), "make": _("Can Make Here")},
			)
			if result["warehouse"]
			else []
		),
		*(_target_columns(result, primary) if primary == "here" else []),
		*_scope_columns(
			result,
			"total",
			{"stock": _("All Warehouses"), "extra": _("Can Build Total"), "make": _("Can Make Total")},
		),
		*(_target_columns(result, primary) if primary == "total" else []),
		{"fieldname": "manufacturer", "label": _("Manufacturer"), "fieldtype": "Data", "width": 130},
		{
			"fieldname": "manufacturer_part_number",
			"label": _("Manufacturer Part Number"),
			"fieldtype": "Data",
			"width": 170,
		},
		{
			"fieldname": "last_purchase_rate",
			"label": _("Last Purchase Rate"),
			"fieldtype": "Currency",
			"width": 140,
		},
	]


def _scope_values(scope, values, is_subassembly):
	if not values:
		return {}
	return {
		f"{scope}_stock": values["stock"],
		f"{scope}_incoming": values["incoming"],
		f"{scope}_extra": values["extra"] if is_subassembly else None,
		f"{scope}_can_make": values["can_make"],
		f"{scope}_required": values["required"],
		f"{scope}_to_build": (values["to_build"] or 0)
		if is_subassembly and values["required"] is not None
		else None,
		f"{scope}_shortage": None if is_subassembly else values["shortage"],
		f"{scope}_order_more": None if is_subassembly else values["order_more"],
	}


def data(result):
	codes = list({row["item_code"] for row in result["rows"]})
	rates = dict(
		frappe.get_all(
			"Item",
			filters={"name": ("in", codes or [""])},
			fields=["name", "last_purchase_rate"],
			as_list=True,
		)
	)
	makers = get_manufacturer_records()
	return [
		{
			"item_code": row["item_code"],
			"item_name": row["item_name"],
			"bom_qty": row["bom_qty"],
			"stock_uom": row["stock_uom"],
			"indent": row["depth"],
			"is_subassembly": cint(row["is_subassembly"]),
			**_scope_values("here", row["here"], row["is_subassembly"]),
			**_scope_values("total", row["total"], row["is_subassembly"]),
			"manufacturer": comma_and(
				makers.get(row["item_code"], {}).get("manufacturer", []), add_quotes=False
			),
			"manufacturer_part_number": comma_and(
				makers.get(row["item_code"], {}).get("manufacturer_part", []), add_quotes=False
			),
			"last_purchase_rate": rates.get(row["item_code"]),
		}
		for row in result["rows"]
	]


def summary(result):
	return [
		*(
			[
				{
					"value": result["can_make_here"],
					"label": _("From {0}").format(result["warehouse"]),
					"datatype": "Int",
				}
			]
			if result["warehouse"]
			else []
		),
		{"value": result["can_make_total"], "label": _("From all warehouses"), "datatype": "Int"},
		*(
			[
				{
					"value": len(result["to_order"]),
					"label": _("Items to Order for {0}").format(result["target"]),
					"datatype": "Int",
					"indicator": "Orange" if result["to_order"] else "Green",
				}
			]
			if result["target"]
			else []
		),
	]
