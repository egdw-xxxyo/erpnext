import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import engine, routes

FLOW = "Етап маршруту"
NOT_STARTED = ("Free", "Scrapped")
FIELDS = [
	"name",
	"production_item",
	"item_name",
	"qty",
	"produced_qty",
	"sales_order",
	"bom_no",
	"production_line",
	"planned_start_date",
]


def _starts_here(order, workplace):
	route = routes.find_route(order.bom_no)
	return bool(route) and any(
		routes._serves(workplace, row.operation) for row in routes.starts(route, order.bom_no)
	)


def started(order):
	return frappe.db.count(
		"Production Unit",
		{"work_order": order, "status": ("not in", NOT_STARTED), "branch": ("in", ["", None])},
	)


def _running():
	return frappe.get_all(
		"Work Order",
		filters={"docstatus": 1, "status": ("in", engine.LIVE_WORK_ORDER)},
		fields=FIELDS,
		order_by="planned_start_date asc, creation asc",
	)


def _row(order):
	taken = started(order.name)
	return {
		"name": order.name,
		"item_code": order.production_item,
		"item_name": order.item_name,
		"qty": flt(order.qty),
		"started": taken,
		"produced_qty": flt(order.produced_qty),
		"left": max(cint(order.qty) - taken, 0),
		"sales_order": order.sales_order,
		"customer": frappe.db.get_value("Sales Order", order.sales_order, "customer_name")
		if order.sales_order
		else None,
		"planned_start": order.planned_start_date,
	}


def queue(workplace):
	return [
		_row(order)
		for order in _running()
		if engine.serial_at_stage(order.production_line) and _starts_here(order, workplace)
	]


def is_entry(workplace):
	return bool(workplace) and any(
		engine.serial_at_stage(order.production_line) and _starts_here(order, workplace)
		for order in _running()
	)


def next_in_queue(workplace):
	return next((row["name"] for row in queue(workplace) if row["left"] > 0), None)


def resolve(workplace, chosen, unit_name):
	found = chosen or next_in_queue(workplace)
	if not found:
		frappe.throw(
			_("Unit {0} is new, and no running Work Order with room left starts at this post").format(
				unit_name
			)
		)
	return found


def check_room(order, stage):
	if stage.branch:
		return
	qty = cint(frappe.db.get_value("Work Order", order, "qty"))
	if started(order) >= qty:
		frappe.throw(
			_("Work Order {0}: {1} of {1} units are already started, choose the next Work Order").format(
				order, qty
			)
		)


def session_panel(session):
	if session.script != FLOW or not is_entry(session.workplace):
		return {}
	chosen = session.context.get("work_order")
	rows = queue(session.workplace)
	return {
		"work_orders": {
			"active": chosen,
			"auto": not chosen,
			"next": chosen or next((row["name"] for row in rows if row["left"] > 0), None),
			"queue": rows,
		}
	}
