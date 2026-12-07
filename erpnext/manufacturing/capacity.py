import math
from collections import defaultdict

import frappe
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import cint, flt

from erpnext.stock.get_item_details import get_conversion_factor

EPSILON = 1e-9
LIMIT = 10**9
REJECTED_PURCHASE_STATE = "Відхилено"
RESERVE_FIELDS = (
	"reserved_qty",
	"reserved_qty_for_production",
	"reserved_qty_for_sub_contract",
	"reserved_qty_for_production_plan",
)


def _stock_rows(item_codes, company, include_rejected):
	if not item_codes:
		return []
	bin_ = frappe.qb.DocType("Bin")
	warehouse = frappe.qb.DocType("Warehouse")
	query = (
		frappe.qb.from_(bin_)
		.join(warehouse)
		.on(warehouse.name == bin_.warehouse)
		.select(
			bin_.item_code,
			bin_.warehouse,
			Sum(bin_.actual_qty).as_("actual"),
			*[Sum(bin_[field]).as_(field) for field in RESERVE_FIELDS],
		)
		.where(bin_.item_code.isin(list(item_codes)))
		.where(warehouse.company == company)
		.where(warehouse.is_group == 0)
		.where(warehouse.disabled == 0)
		.groupby(bin_.item_code, bin_.warehouse)
	)
	if not include_rejected:
		query = query.where(warehouse.is_rejected_warehouse == 0)
	return query.run(as_dict=True)


def _ordered_rows(item_codes, company):
	if not item_codes:
		return []
	bin_ = frappe.qb.DocType("Bin")
	warehouse = frappe.qb.DocType("Warehouse")
	return (
		frappe.qb.from_(bin_)
		.join(warehouse)
		.on(warehouse.name == bin_.warehouse)
		.select(bin_.item_code, bin_.warehouse, bin_.ordered_qty.as_("qty"))
		.where(bin_.item_code.isin(list(item_codes)))
		.where(warehouse.company == company)
		.where(bin_.ordered_qty > 0)
		.run(as_dict=True)
	)


def _draft_purchase_rows(item_codes, company):
	if not item_codes:
		return []
	order = frappe.qb.DocType("Consolidated Purchase Order")
	item = frappe.qb.DocType("Consolidated Purchase Order Item")
	rows = (
		frappe.qb.from_(item)
		.join(order)
		.on(order.name == item.parent)
		.select(
			item.item_code,
			item.uom,
			item.qty,
			Coalesce(item.warehouse, order.set_warehouse).as_("warehouse"),
		)
		.where(item.parenttype == "Consolidated Purchase Order")
		.where(item.item_code.isin(list(item_codes)))
		.where(order.company == company)
		.where(order.docstatus == 0)
		.where(Coalesce(order.workflow_state, "") != REJECTED_PURCHASE_STATE)
		.run(as_dict=True)
	)
	stock_uoms = dict(
		frappe.get_all(
			"Item", filters={"name": ("in", list(item_codes))}, fields=["name", "stock_uom"], as_list=True
		)
	)
	return [
		frappe._dict(
			item_code=row.item_code,
			warehouse=row.warehouse,
			qty=flt(row.qty)
			* (
				1
				if not row.uom or row.uom == stock_uoms.get(row.item_code)
				else flt(get_conversion_factor(row.item_code, row.uom).get("conversion_factor")) or 1
			),
		)
		for row in rows
	]


def _incoming(rows, warehouse):
	scoped = [row for row in rows if not warehouse or row.warehouse == warehouse]
	return {
		code: sum(flt(row.qty) for row in scoped if row.item_code == code)
		for code in {row.item_code for row in scoped}
	}


def _free(row, reserves):
	reserved = sum(flt(row[field]) for field in RESERVE_FIELDS) if reserves else 0
	return max(flt(row.actual) - reserved, 0)


def _available(rows, warehouse, reserves):
	scoped = [row for row in rows if not warehouse or row.warehouse == warehouse]
	return {
		code: sum(_free(row, reserves) for row in scoped if row.item_code == code)
		for code in {row.item_code for row in scoped}
	}


def _lines(bom_name):
	bom = frappe.get_cached_doc("BOM", bom_name)
	stock_items = set(
		frappe.get_all(
			"Item",
			filters={"name": ("in", [row.item_code for row in bom.items]), "is_stock_item": 1},
			pluck="name",
		)
	)
	rows = [row for row in bom.items if row.item_code in stock_items and not row.sourced_by_supplier]
	per_unit = defaultdict(float)
	for row in rows:
		per_unit[row.item_code] += flt(row.stock_qty) / flt(bom.quantity or 1)
	first = {row.item_code: row for row in reversed(rows)}
	return [
		frappe._dict(
			item_code=code,
			item_name=first[code].item_name,
			stock_uom=first[code].stock_uom,
			per_unit=qty,
			bom_no=next((row.bom_no for row in rows if row.item_code == code and row.bom_no), None),
		)
		for code, qty in per_unit.items()
		if qty > 0
	]


def _graph(root, nested):
	if not nested:
		return {}

	def walk(graph, lines, path):
		for line in lines:
			if line.bom_no and line.item_code not in path and line.item_code not in graph:
				graph = {**graph, line.item_code: _lines(line.bom_no)}
				graph = walk(graph, graph[line.item_code], path | {line.item_code})
		return graph

	return walk({}, root, frozenset())


def _tree(lines, graph, depth=0, factor=1.0, path=frozenset()):
	return [
		node
		for line in lines
		for node in [
			frappe._dict(line=line, depth=depth, per_unit=line.per_unit * factor),
			*(
				_tree(
					graph[line.item_code], graph, depth + 1, line.per_unit * factor, path | {line.item_code}
				)
				if line.item_code in graph and line.item_code not in path
				else []
			),
		]
	]


def _order(root, graph):
	depth = {}
	for node in _tree(root, graph):
		depth[node.line.item_code] = max(depth.get(node.line.item_code, 0), node.depth)
	return sorted(depth, key=depth.get)


def _plan(count, lines, graph, order, available):
	demand = defaultdict(float)
	build = {}
	short = {}
	for line in lines:
		demand[line.item_code] += line.per_unit * count
	for code in order:
		need = demand[code] - available.get(code, 0)
		if need <= EPSILON:
			continue
		if code in graph:
			build[code] = need
			for line in graph[code]:
				demand[line.item_code] += line.per_unit * need
		else:
			short[code] = need
	return frappe._dict(demand=dict(demand), build=build, short=short)


def _capacity(lines, graph, order, available):
	if not lines:
		return 0

	def fits(count):
		return not _plan(count, lines, graph, order, available).short

	high = 1
	while high < LIMIT and fits(high):
		high *= 2
	low = high // 2 if high > 1 else 0
	while high - low > 1:
		middle = (low + high) // 2
		low, high = (middle, high) if fits(middle) else (low, middle)
	return low


def _scope(root, graph, order, available, target, incoming):
	return frappe._dict(
		count=_capacity(root, graph, order, available),
		available=available,
		incoming=incoming,
		extra={code: _capacity(lines, graph, order, available) for code, lines in graph.items()},
		plan=_plan(target, root, graph, order, available) if target else None,
	)


def _values(node, scope):
	code = node.line.item_code
	stock = scope.available.get(code, 0)
	extra = scope.extra.get(code)
	shortage = scope.plan.short.get(code, 0) if scope.plan else None
	incoming = scope.incoming.get(code, 0)
	return {
		"stock": stock,
		"incoming": incoming,
		"extra": extra,
		"can_make": max(math.floor((stock + (extra or 0)) / node.per_unit + EPSILON), 0),
		"required": scope.plan.demand.get(code, 0) if scope.plan else None,
		"to_build": scope.plan.build.get(code) if scope.plan else None,
		"shortage": shortage,
		"order_more": None if shortage is None else max(shortage - incoming, 0),
	}


def _row(node, graph, here, total):
	return {
		"item_code": node.line.item_code,
		"item_name": node.line.item_name,
		"stock_uom": node.line.stock_uom,
		"depth": node.depth,
		"bom_qty": node.line.per_unit,
		"per_unit": node.per_unit,
		"is_subassembly": node.line.item_code in graph,
		"here": here and _values(node, here),
		"total": _values(node, total),
	}


def _to_order(scope, root, graph):
	if not scope.plan:
		return []
	lines = {line.item_code: line for lines in [root, *graph.values()] for line in lines}
	return sorted(
		(
			{
				"item_code": code,
				"item_name": lines[code].item_name,
				"stock_uom": lines[code].stock_uom,
				"qty": qty - scope.incoming.get(code, 0),
			}
			for code, qty in scope.plan.short.items()
			if qty - scope.incoming.get(code, 0) > EPSILON
		),
		key=lambda row: row["item_name"] or row["item_code"],
	)


def analyse(bom, warehouse=None, reserves=0, include_rejected=0, nested=0, target=0):
	doc = frappe.get_doc("BOM", bom)
	doc.check_permission("read")
	reserves, include_rejected, nested, target = (
		cint(reserves),
		cint(include_rejected),
		cint(nested),
		cint(target),
	)
	root = _lines(doc.name)
	graph = _graph(root, nested)
	order = _order(root, graph)
	stock = _stock_rows(order, doc.company, include_rejected)
	purchase = [*_ordered_rows(order, doc.company), *_draft_purchase_rows(order, doc.company)]
	total = _scope(root, graph, order, _available(stock, None, reserves), target, _incoming(purchase, None))
	here = (
		_scope(
			root,
			graph,
			order,
			_available(stock, warehouse, reserves),
			target,
			_incoming(purchase, warehouse),
		)
		if warehouse
		else None
	)
	return {
		"item": doc.item,
		"company": doc.company,
		"warehouse": warehouse,
		"nested": nested,
		"target": target,
		"rows": [_row(node, graph, here, total) for node in _tree(root, graph)],
		"can_make_here": here and here.count,
		"can_make_total": total.count,
		"to_order": _to_order(here or total, root, graph),
	}


def item_stock(item_code, company, warehouse=None, reserves=0, include_rejected=0):
	frappe.has_permission("Item", "read", item_code, throw=True)
	rows = _stock_rows([item_code], company, cint(include_rejected))
	purchase = [*_ordered_rows([item_code], company), *_draft_purchase_rows([item_code], company)]
	item = frappe.db.get_value(
		"Item", item_code, ["item_name", "stock_uom", "last_purchase_rate"], as_dict=True
	)
	return {
		"item_code": item_code,
		"item_name": item.item_name,
		"stock_uom": item.stock_uom,
		"rate": flt(item.last_purchase_rate),
		"here": _available(rows, warehouse, cint(reserves)).get(item_code, 0) if warehouse else None,
		"total": _available(rows, None, cint(reserves)).get(item_code, 0),
		"incoming": _incoming(purchase, warehouse).get(item_code, 0),
	}
