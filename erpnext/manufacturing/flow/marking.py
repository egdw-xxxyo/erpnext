import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from erpnext.manufacturing.flow import requirements, routes


def route_blanks(route):
	if not requirements.blank_branches(route):
		return []
	return list(
		dict.fromkeys(
			code for bom in routes.route_boms(route, is_active=1) for code in requirements.blanks(route, bom)
		)
	)


def markable_items():
	active = frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
	return list(dict.fromkeys(code for route in active for code in route_blanks(route)))


def _needed(route, work_order):
	return requirements.blanks(route, frappe.db.get_value("Work Order", work_order, "bom_no"))


def check_marked(route, work_order, unit_name):
	if not requirements.blank_branches(route):
		return
	needed = _needed(route, work_order)
	base = frappe.db.get_value("Production Unit", unit_name, "base_item")
	if base in needed:
		return
	wanted = ", ".join(needed)
	frappe.throw(
		_("Unit {0} is marked as {1}, Work Order {2} needs {3}").format(unit_name, base, work_order, wanted)
		if base
		else _("Unit {0} is not marked: Work Order {1} needs {2}").format(unit_name, work_order, wanted)
	)


def base_components(unit, stage_no):
	if not unit.get("base_item") or unit.base_item not in _needed(unit.route, unit.work_order):
		return []
	line = next(
		line
		for line in requirements.layout(unit.route, requirements.work_order_items(unit.work_order))
		if line.item_code == unit.base_item
	)
	warehouse = requirements.needed_warehouse(unit, unit.base_item)
	return [
		{
			"item_code": unit.base_item,
			"qty": flt(line.qty),
			"stage_no": line.stage_no or stage_no,
			"warehouse": warehouse,
			"source_warehouse": warehouse,
		}
	]


def check_not_blank(unit_name):
	base = frappe.db.get_value("Production Unit", unit_name, "base_item")
	if base:
		frappe.throw(_("Unit {0} is marked as {1} and starts on the main line").format(unit_name, base))


def check_markable(item_code):
	if item_code not in markable_items():
		frappe.throw(_("{0} is not marked with unit numbers on any active route").format(item_code))


def mark(unit_name, item_code, employee=None):
	check_markable(item_code)
	unit = frappe.get_doc("Production Unit", unit_name, for_update=True)
	if unit.status != "Free":
		frappe.throw(_("Unit {0} is already in use").format(unit_name))
	previous = unit.base_item
	if previous != item_code:
		unit.update({"base_item": item_code, "marked_by": employee, "marked_on": now_datetime()})
		unit.save(ignore_permissions=True)
	return previous


def marked_count(item_code):
	return frappe.db.count("Production Unit", {"base_item": item_code, "status": "Free"})


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def markable_query(
	doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | str | None
):
	return frappe.get_list(
		"Item",
		filters={"name": ("in", markable_items() or [""])},
		or_filters={"name": ("like", f"%{txt}%"), "item_name": ("like", f"%{txt}%")},
		fields=["name", "item_name"],
		start=start,
		page_length=page_len,
		as_list=True,
	)


@frappe.whitelist(methods=["POST"])
def mark_units(names: str | list, item_code: str):
	frappe.only_for(("Manufacturing Manager", "Manufacturing User", "System Manager"))
	employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
	units = frappe.parse_json(names)
	[mark(name, item_code, employee) for name in units]
	return len(units)
