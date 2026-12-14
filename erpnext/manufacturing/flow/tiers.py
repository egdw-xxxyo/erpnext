import frappe
from frappe import _

from erpnext.manufacturing.flow import routes


def sub_bom(item_code, bom_no=None):
	return bom_no or frappe.db.get_value(
		"BOM", {"item": item_code, "is_default": 1, "is_active": 1, "docstatus": 1}
	)


def _rows(bom):
	return frappe.get_all(
		"BOM Item",
		filters={"parent": bom, "parenttype": "BOM"},
		fields=["item_code", "item_name", "bom_no", "operation"],
		order_by="idx asc",
	)


def _only_operation(bom):
	operations = list(routes.bom_operations(bom))
	return operations[0] if len(operations) == 1 else None


def _tier(row, child, operation, seen):
	route = routes.find_route(child)
	return {
		"item_code": row.item_code,
		"item_name": row.item_name,
		"bom": child,
		"route": route,
		"operation": row.operation or operation,
		"children": of_bom(child, seen) if route else [],
	}


def of_bom(bom, seen=()):
	trail = (*seen, bom)
	return [
		_tier(row, child, _only_operation(bom), trail)
		for row in _rows(bom)
		for child in [sub_bom(row.item_code, row.bom_no)]
		if child and child not in trail
	]


def flat(found):
	return [tier for row in found for tier in [row, *flat(row["children"])]]


def routed(bom):
	return [tier for tier in flat(of_bom(bom)) if tier["route"]]


def keep_single_level(doc, method=None):
	if not doc.get("use_multi_level_bom") or not doc.get("bom_no"):
		return
	if not routed(doc.bom_no):
		return
	found = [tier for tier in of_bom(doc.bom_no) if tier["route"]]
	doc.use_multi_level_bom = 0
	doc.set("required_items", [])
	frappe.msgprint(
		_("Multi-level BOM is turned off: {0} are made by their own work orders on their own routes").format(
			", ".join(dict.fromkeys(tier["item_name"] for tier in found))
		),
		indicator="orange",
		alert=True,
	)


def problems(route, bom):
	stages = {row.operation for row in routes.route_doc(route).stages}
	return [
		_("{0} is made on route {1}, but the BOM does not say at which stage it is used").format(
			tier["item_name"], tier["route"]
		)
		if not tier["operation"]
		else _("{0} from route {1} is used at operation {2}, which is not a stage of the route").format(
			tier["item_name"], tier["route"], tier["operation"]
		)
		for tier in of_bom(bom)
		if tier["route"] and tier["operation"] not in stages
	]
