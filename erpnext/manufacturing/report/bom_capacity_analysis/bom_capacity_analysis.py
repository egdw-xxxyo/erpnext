import frappe
from frappe import _
from frappe.utils import cint, comma_and, escape_html, flt, fmt_money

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
	rates = purchase_rates([row["item_code"] for row in result["rows"]])
	to_order = priced(result["to_order"], rates)
	currency = frappe.get_cached_value("Company", result["company"], "default_currency")
	message = "".join(
		[
			item_check(filters, result, currency),
			section_html(
				_("BOM Summary: {0}").format(
					frappe.get_cached_value("Item", result["item"], "item_name") or result["item"]
				),
				summary(result, to_order),
				currency,
			),
		]
	)
	if filters.to_order_only and result["target"]:
		return order_columns(), to_order, message
	return columns(result), data(result, rates), message


def purchase_rates(codes):
	return dict(
		frappe.get_all(
			"Item",
			filters={"name": ("in", list(set(codes)) or [""])},
			fields=["name", "last_purchase_rate"],
			as_list=True,
		)
	)


def priced(rows, rates):
	return [
		{
			**row,
			"last_purchase_rate": flt(rates.get(row["item_code"])),
			"amount": flt(row["qty"]) * flt(rates.get(row["item_code"])),
		}
		for row in rows
	]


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
		{
			"fieldname": "last_purchase_rate",
			"label": _("Last Purchase Rate"),
			"fieldtype": "Currency",
			"width": 140,
		},
		{"fieldname": "amount", "label": _("Amount to Order"), "fieldtype": "Currency", "width": 140},
	]


def bom_line(result, item_code):
	scope = "here" if result["warehouse"] else "total"
	return next(
		(
			frappe._dict(
				required=flt(row[scope]["required"]),
				to_build=flt(row[scope]["to_build"]),
				is_subassembly=row["is_subassembly"],
			)
			for row in result["rows"]
			if row["item_code"] == item_code and row[scope] and row[scope]["required"] is not None
		),
		None,
	)


def item_check(filters, result, currency):
	if not filters.check_item:
		return ""
	stock = item_stock(
		filters.check_item,
		result["company"],
		warehouse=filters.warehouse,
		reserves=filters.show_free_stock,
		include_rejected=filters.include_rejected,
	)
	manual = flt(filters.check_qty)
	line = None if manual > 0 else bom_line(result, filters.check_item)
	need = manual if manual > 0 else line and line.required
	return section_html(
		_("Item Check: {0}").format(stock["item_name"] or stock["item_code"]),
		item_cards(filters, stock, need, line, result["target"]),
		currency,
	)


def item_cards(filters, stock, need, line, target):
	on_hand = stock["here"] if filters.warehouse else stock["total"]
	return [
		*(
			[
				{
					"value": stock["here"],
					"label": _("In {0}, {1}").format(filters.warehouse, _(stock["stock_uom"])),
					"datatype": "Float",
					"indicator": "Blue",
				}
			]
			if filters.warehouse
			else []
		),
		{
			"value": stock["total"],
			"label": _("In All Warehouses, {0}").format(_(stock["stock_uom"])),
			"datatype": "Float",
			"indicator": "Blue",
		},
		{
			"value": stock["incoming"],
			"label": _("In Purchasing, {0}").format(_(stock["stock_uom"])),
			"datatype": "Float",
			"indicator": "Blue",
		},
		*(need_cards(need, line, target, on_hand, stock) if need else []),
	]


def need_cards(need, line, target, on_hand, stock):
	balance = on_hand + stock["incoming"] - need
	return [
		{
			"value": need,
			"label": _("Needed for {0}").format(target) if line else _("Entered Manually"),
			"datatype": "Float",
		},
		{
			"value": balance,
			"label": _("Balance after {0}, {1}").format(frappe.format(need, "Float"), _(stock["stock_uom"])),
			"datatype": "Float",
			"indicator": "Red" if balance < 0 else "Green",
		},
		*(
			build_cards(line.to_build, stock)
			if line and line.is_subassembly
			else order_cards(max(-balance, 0), stock)
		),
	]


def build_cards(to_build, stock):
	return [
		{
			"value": to_build,
			"label": _("To Build, {0}").format(_(stock["stock_uom"])),
			"datatype": "Float",
			"indicator": "Orange" if to_build else "Green",
		}
	]


def order_cards(order, stock):
	return [
		{
			"value": order,
			"label": _("Order More, {0}").format(_(stock["stock_uom"])),
			"datatype": "Float",
			"indicator": "Red" if order else "Green",
		},
		{
			"value": order * stock["rate"],
			"label": _("Amount to Order") if stock["rate"] else _("Order Amount (no purchase rate)"),
			"datatype": "Currency",
			"indicator": "Red" if order else "Green",
		},
	]


def card_html(card, currency):
	value = (
		fmt_money(card["value"], currency=currency)
		if card["datatype"] == "Currency"
		else frappe.format(card["value"], card["datatype"])
	)
	return (
		'<div class="summary-item">'
		f'<span class="summary-label">{escape_html(card["label"])}</span>'
		f'<div class="summary-value {(card.get("indicator") or "").lower()}">{value}</div>'
		"</div>"
	)


def section_html(title, cards, currency):
	return (
		'<div class="bom-capacity-section">'
		f'<div style="margin: 0 1rem; font-weight: 600">{escape_html(title)}</div>'
		f'<div class="report-summary">{"".join(card_html(card, currency) for card in cards)}</div>'
		"</div>"
	)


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
		{
			"fieldname": f"{scope}_order_amount",
			"label": _("Amount to Order"),
			"fieldtype": "Currency",
			"width": 140,
		},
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


def _scope_values(scope, values, is_subassembly, rate):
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
		f"{scope}_order_amount": None
		if is_subassembly or values["order_more"] is None
		else flt(values["order_more"]) * flt(rate),
	}


def data(result, rates):
	makers = get_manufacturer_records()
	return [
		{
			"item_code": row["item_code"],
			"item_name": row["item_name"],
			"bom_qty": row["bom_qty"],
			"stock_uom": row["stock_uom"],
			"indent": row["depth"],
			"is_subassembly": cint(row["is_subassembly"]),
			**_scope_values("here", row["here"], row["is_subassembly"], rates.get(row["item_code"])),
			**_scope_values("total", row["total"], row["is_subassembly"], rates.get(row["item_code"])),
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


def summary(result, to_order):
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
		*(amount_cards(result, to_order) if result["target"] else []),
	]


def amount_cards(result, to_order):
	unpriced = [row for row in to_order if not row["last_purchase_rate"]]
	return [
		{
			"value": sum(row["amount"] for row in to_order),
			"label": _("Order Amount for {0}").format(result["target"]),
			"datatype": "Currency",
			"indicator": "Orange" if to_order else "Green",
		},
		*(
			[
				{
					"value": len(unpriced),
					"label": _("Items Without Purchase Rate"),
					"datatype": "Int",
					"indicator": "Red",
				}
			]
			if unpriced
			else []
		),
	]
