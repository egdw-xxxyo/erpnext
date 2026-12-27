import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import batch_qc, counted, engine, marking, requirements, routes, tiers

DONE_ORDERS = 50
ORDER_FIELDS = [
	"name",
	"production_item",
	"item_name",
	"bom_no",
	"qty",
	"produced_qty",
	"status",
	"production_line",
	"sales_order",
	"production_plan",
]
IDLE_STATUSES = ("In Work", "Manufactured")


def _orders(route, statuses, limit=0, name=None):
	return [
		order
		for order in frappe.get_all(
			"Work Order",
			filters={
				"docstatus": 1,
				"status": ("in", statuses),
				"bom_no": ("in", routes.route_boms(route) or [""]),
				"production_line": ("is", "set"),
				**({"name": name} if name else {}),
			},
			fields=ORDER_FIELDS,
			order_by="creation desc",
			limit=limit,
		)
		if engine.serial_at_stage(order.production_line)
	]


def _units(orders):
	return frappe.get_all(
		"Production Unit",
		filters={"work_order": ("in", [order.name for order in orders] or [""])},
		fields=["name", "status", "route", "branch", "next_stage", "work_order"],
	)


def _rows(units):
	return frappe.get_all(
		"Production Unit Stage",
		filters={"parenttype": "Production Unit", "parent": ("in", [unit.name for unit in units] or [""])},
		fields=["parent", "operation", "result", "workstation", "finished_on", "idx"],
		order_by="parent asc, idx asc",
	)


def _due(unit):
	stages = routes.route_doc(unit.route).stages if unit.route and unit.next_stage else []
	return stages[unit.next_stage - 1].operation if 0 < unit.next_stage <= len(stages) else None


def _stage_counts(stage, units, rows):
	here = [row for row in rows if row.operation == stage.operation]
	running = [row for row in here if not row.finished_on]
	busy = {row.parent for row in rows if not row.finished_on}
	last = {row.parent: row for row in rows if row.result == "Repair"}

	def stopped_here(status):
		return sum(
			1
			for unit in units
			if unit.status == status and unit.name in last and last[unit.name].operation == stage.operation
		)

	return {
		"operation": stage.operation,
		"waiting": sum(
			1
			for unit in units
			if unit.status in IDLE_STATUSES and unit.name not in busy and _due(unit) == stage.operation
		),
		"working": len(running),
		"machines": len({row.workstation for row in running if row.workstation}),
		"passed": len({row.parent for row in here if row.result == "Passed"}),
		"repair": stopped_here("Under Repair"),
		"scrapped": stopped_here("Scrapped"),
	}


def _piece_counts(stage, route, orders):
	found = [
		counted.progress(order, route, stage)
		for order in orders
		if stage.operation in routes.bom_operations(order.bom_no)
	]
	return {
		"operation": stage.operation,
		"counted": 1,
		"needed": sum(row["needed"] for row in found),
		"waiting": sum(max(row["can"] or 0, 0) for row in found),
		"working": 0,
		"machines": 0,
		"passed": sum(row["done"] for row in found),
		"repair": 0,
		"scrapped": sum(row["rejected"] for row in found),
	}


def _loaded(units):
	operations = {unit.name: unit.route for unit in units if unit.status != "Scrapped" and unit.route}
	components = frappe.get_all(
		"Production Unit Component",
		filters={
			"parenttype": "Production Unit",
			"parent": ("in", list(operations) or [""]),
			"warehouse": ("is", "set"),
			"reserved": 0,
		},
		fields=["parent", "item_code", "stage_no", "qty"],
	)
	return [
		(row.item_code, _operation(operations[row.parent], row.stage_no), flt(row.qty)) for row in components
	]


def _operation(route, stage_no):
	stages = routes.route_doc(route).stages
	return stages[stage_no - 1].operation if 0 < (stage_no or 0) <= len(stages) else None


def _left(order):
	return max(flt(order.qty) - flt(order.produced_qty), 0)


def _demand(orders):
	rows = _order_demand(orders)
	known = {code: operation for code, operation, _qty in rows if operation}
	return [(code, operation or known.get(code), qty) for code, operation, qty in rows]


def _order_demand(orders):
	return [
		(code, operation, qty * _left(order))
		for order in orders
		for code, operation, qty, _flags in requirements.work_order_items(order.name)
	]


def _total(rows, item_code, operation):
	return sum(qty for code, op, qty in rows if code == item_code and op == operation)


def _stock(item_code, company):
	warehouses = frappe.get_all(
		"Warehouse", filters={"company": company, "is_group": 0, "is_rejected_warehouse": 0}, pluck="name"
	)
	excluded = {
		warehouse
		for line in frappe.get_all(
			"Production Line", filters={"company": company}, fields=["wip_warehouse", "reject_warehouse"]
		)
		for warehouse in (line.wip_warehouse, line.reject_warehouse)
	}
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Bin",
			filters={
				"item_code": item_code,
				"warehouse": ("in", [w for w in warehouses if w not in excluded] or [""]),
			},
			pluck="actual_qty",
		)
	)


def _part(item_code, operation, needed, company):
	item = frappe.get_cached_value("Item", item_code, ["item_name", "stock_uom"], as_dict=True)
	stocked = _stock(item_code, company)
	return {
		"item_code": item_code,
		"operation": operation,
		"item_name": item.item_name,
		"uom": item.stock_uom,
		"needed": flt(needed, 3),
		"stock": flt(stocked, 3),
		"short": flt(max(needed - stocked, 0), 3),
	}


def _parts(orders, units, company):
	demand, loaded = _demand(orders), _loaded(units)
	keys = list(dict.fromkeys((code, operation) for code, operation, _qty in demand))
	return [
		_part(
			code,
			operation,
			max(_total(demand, code, operation) - _total(loaded, code, operation), 0),
			company,
		)
		for code, operation in keys
	]


def _blank(item_code, parts):
	needed = sum(part["needed"] for part in parts if part["item_code"] == item_code)
	ready = marking.marked_count(item_code)
	return {
		"item_code": item_code,
		"item_name": frappe.get_cached_value("Item", item_code, "item_name"),
		"needed": needed,
		"ready": ready,
		"stock": next((part["stock"] for part in parts if part["item_code"] == item_code), 0),
		"short": max(needed - ready, 0),
	}


def _batches(route, merge_operation, parts):
	tracked = [
		part
		for part in parts
		if part["operation"] == merge_operation
		and frappe.get_cached_value("Item", part["item_code"], "has_batch_no")
	]
	waiting = {
		part["item_code"]: frappe.db.count(
			"Batch", {"item": part["item_code"], "qc_status": batch_qc.NEEDS, "disabled": 0}
		)
		for part in tracked
	}
	return [{**part, "to_inspect": waiting[part["item_code"]]} for part in tracked]


def _branch(route, row, units, parts, orders):
	return {
		"branch_name": row.branch_name,
		"ready": sum(1 for unit in units if unit.branch == row.branch_name and unit.status == "Ready")
		if row.tracks == "Unit"
		else sum(counted.ready_of(order, route, row) for order in orders)
		if row.tracks == "Quantity"
		else None,
		"blanks": [_blank(item, parts) for item in marking.route_blanks(route)]
		if row.tracks == "Blank"
		else [],
		"batches": _batches(route, row.merge_operation, parts) if row.tracks == "Batch" else [],
	}


def _customer(sales_order):
	return sales_order and frappe.get_cached_value("Sales Order", sales_order, "customer_name")


def _order_line(order, units):
	mine = [unit for unit in units if unit.work_order == order.name and not unit.branch]
	return {
		"name": order.name,
		"sales_order": order.sales_order,
		"customer": _customer(order.sales_order),
		"item_code": order.production_item,
		"item_name": order.item_name,
		"qty": order.qty,
		"produced_qty": order.produced_qty,
		"status": order.status,
		"status_label": _(order.status),
		"working": sum(1 for unit in mine if unit.status in IDLE_STATUSES),
		"repair": sum(1 for unit in mine if unit.status == "Under Repair"),
		"scrapped": sum(1 for unit in mine if unit.status == "Scrapped"),
	}


def _option(order):
	return {
		"name": order.name,
		"sales_order": order.sales_order,
		"customer": _customer(order.sales_order),
		"item_name": order.item_name or order.production_item,
		"qty": order.qty,
		"produced_qty": order.produced_qty,
	}


def _stages(doc, orders):
	units = _units(orders)
	rows = _rows(units)
	parts = _parts(orders, units, doc.company)
	return {
		"stages": [
			_piece_counts(stage, doc.name, orders)
			if routes.counted_branch(doc.name, stage)
			else _stage_counts(stage, units, rows)
			for stage in doc.stages
		],
		"parts": parts,
		"branches": [_branch(doc.name, row, units, parts, orders) for row in doc.branches],
		"units": units,
	}


def _chosen(live, work_order, sales_order):
	return [
		order
		for order in live
		if (not work_order or order.name == work_order)
		and (work_order or not sales_order or order.sales_order == sales_order)
	]


@frappe.whitelist()
def summary(route: str, work_order: str | None = None, sales_order: str | None = None):
	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("read")
	live = _orders(route, engine.LIVE_WORK_ORDER)
	chosen = _chosen(live, work_order, sales_order)
	done = _orders(route, ["Completed"])
	found = _stages(doc, chosen)
	return {
		**{key: value for key, value in found.items() if key != "units"},
		"work_order": work_order or None,
		"sales_order": sales_order if sales_order and not work_order else None,
		"orders": [_order_line(order, _units(chosen)) for order in chosen],
		"tiers": _tiers(_boms(doc), doc.company, chosen, work_order, sales_order),
		"done_orders": [_order_line(order, _units(done[:DONE_ORDERS])) for order in done[:DONE_ORDERS]],
		"done_total": len(done),
		"boms": _boms(doc),
		"order_options": [_option(order) for order in live],
		"open_orders": len(live),
	}


def _route_of(order):
	return routes.find_route(order.bom_no) or frappe.db.get_value(
		"Production Unit", {"work_order": order.name, "route": ("is", "set")}, "route"
	)


@frappe.whitelist()
def order_progress(work_order: str):
	frappe.has_permission("Work Order", "read", work_order, throw=True)
	order = frappe.db.get_value("Work Order", work_order, [*ORDER_FIELDS, "company"], as_dict=True)
	route = _route_of(order)
	if not route:
		return None
	doc = frappe.get_doc("Process Route", route)
	found = _stages(doc, [order])
	names = {stage.operation: stage.stage_name for stage in doc.stages}
	return {
		"route": route,
		"order": _order_line(order, found["units"]),
		"stages": [
			{**row, "stage_name": names.get(row["operation"]), "branch": stage.branch}
			for row, stage in zip(found["stages"], doc.stages, strict=True)
		],
		"short": [part for part in found["parts"] if part["short"]],
	}


def _boms(doc):
	return list(dict.fromkeys([*(row.bom for row in doc.boms), *routes.route_boms(doc.name)]))


@frappe.whitelist()
def norms(route: str, bom: str):
	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("read")
	if bom not in _boms(doc):
		frappe.throw(_("BOM {0} is not on route {1}").format(bom, route))
	return _norms(doc, bom)


def _norms(doc, bom):
	entry = doc.stock_operation()
	return [
		{
			"operation": row.operation or entry,
			"item_code": row.item_code,
			"item_name": row.item_name,
			"qty": flt(row.qty, 6),
			"uom": row.uom,
			"scan": row.scan,
			"blank": row.blank,
		}
		for row in requirements.layout(doc.name, requirements.bom_items(bom))
	]


@frappe.whitelist()
def sales_order_progress(sales_order: str):
	frappe.has_permission("Sales Order", "read", sales_order, throw=True)
	orders = frappe.get_all(
		"Work Order",
		filters={"sales_order": sales_order, "docstatus": 1},
		fields=[*ORDER_FIELDS, "company"],
		order_by="creation desc",
	)
	units = _units(orders)
	return [
		{**_order_line(order, units), "route": route, "stages": _unit_stages(route, order, units)}
		for order in orders
		for route in [_route_of(order)]
	]


def _unit_stages(route, order, units):
	if not route:
		return []
	names = {row.operation: row.stage_name for row in routes.route_doc(route).stages}
	mine = [unit for unit in units if unit.work_order == order.name and not unit.branch]
	due = [names.get(_due(unit)) for unit in mine if unit.status in IDLE_STATUSES]
	return [
		{"stage_name": name, "count": due.count(name)} for name in dict.fromkeys(part for part in due if part)
	]


def _linked(orders, parents, by_sales):
	plans = {order.production_plan for order in parents if order.production_plan}
	sales = {order.sales_order for order in parents if order.sales_order} if by_sales else set()
	return [
		order
		for order in orders
		if (order.production_plan and order.production_plan in plans)
		or (order.sales_order and order.sales_order in sales)
	]


def _tier_counts(doc, orders):
	units = _units(orders)
	rows = _rows(units)
	return {stage.operation: _stage_counts(stage, units, rows) for stage in doc.stages if not stage.branch}


def _tier(tier, parents, scoped, by_sales, company, key):
	doc = routes.route_doc(tier["route"])
	live = _orders(tier["route"], engine.LIVE_WORK_ORDER)
	orders = _linked(live, parents, by_sales) if scoped else live
	counts = _tier_counts(doc, orders)
	return {
		"key": key,
		"item_code": tier["item_code"],
		"item_name": tier["item_name"],
		"bom": tier["bom"],
		"route": tier["route"],
		"route_name": doc.route_name,
		"operation": tier["operation"],
		"orders": len(orders),
		"stock": flt(_stock(tier["item_code"], company), 3),
		"other_branches": len(doc.branches),
		"stages": [
			{"stage_name": stage.stage_name, "operation": stage.operation, **counts.get(stage.operation, {})}
			for stage in doc.stages
			if not stage.branch
		],
		"norms": _norms(doc, tier["bom"]),
		"children": [
			_tier(child, orders, scoped, by_sales, company, f"{key}/{child['route']}@{child['operation']}")
			for child in tier["children"]
			if child["route"]
		],
	}


def _place(tier):
	return tier["route"], tier["operation"]


@frappe.whitelist()
def draft_tiers(boms: str | list, route: str | None = None, company: str | None = None):
	frappe.has_permission("Process Route", "read", route or None, throw=True)
	picked = [
		*(bom for bom in frappe.parse_json(boms) if frappe.has_permission("BOM", "read", bom)),
		*(routes.route_boms(route) if route else []),
	]
	return _tiers(list(dict.fromkeys(picked)), company, [], None, None)


def _tiers(boms, company, chosen, work_order, sales_order):
	scoped = bool(work_order or sales_order)
	by_sales = bool(sales_order) and not work_order
	pairs = [(bom, tier) for bom in boms for tier in tiers.of_bom(bom) if tier["route"]]
	keys = list(dict.fromkeys(_place(tier) for _bom, tier in pairs))
	return [
		{
			**_tier(
				next(tier for _bom, tier in pairs if _place(tier) == key),
				chosen,
				scoped,
				by_sales,
				company,
				f"{key[0]}@{key[1]}",
			),
			"parent_boms": [bom for bom, tier in pairs if _place(tier) == key],
		}
		for key in keys
	]
