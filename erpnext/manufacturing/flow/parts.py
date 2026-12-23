from itertools import chain

import frappe
from frappe import _

from erpnext.manufacturing.flow import requirements, routes


def of(unit_name):
	return frappe.get_all(
		"Production Unit", filters={"merged_into": unit_name}, pluck="name", order_by="branch asc, name asc"
	)


def descendants(unit_name):
	return list(chain.from_iterable([name, *descendants(name)] for name in of(unit_name)))


def ready_unit(code):
	name = frappe.db.exists("Production Unit", code)
	return name if name and frappe.db.get_value("Production Unit", name, "status") == "Ready" else None


def _joined(unit_name):
	return set(
		frappe.get_all("Production Unit", filters={"merged_into": unit_name}, pluck="branch", distinct=True)
	)


def missing(unit, stage):
	joined = _joined(unit.name)
	bom = routes.unit_bom(unit)
	return [
		row.branch_name
		for row in routes.joining(unit.route, stage.operation, bom)
		if row.branch_name not in joined
	]


def check_joined(unit, stage):
	absent = missing(unit, stage)
	if absent:
		frappe.throw(_("Scan the parts first: {0}").format(", ".join(absent)))


def check_assembled(unit):
	[check_joined(unit, stage) for stage in routes.unit_path(unit)]


def _make_up(route, branch, bom):
	operations = {
		stage.operation for name in routes.upstream(route, branch) for stage in routes.path(route, name, bom)
	}
	return sorted(
		(code, operation, round(qty, 6))
		for code, operation, qty, _flags in requirements.bom_items(bom)
		if operation in operations
	)


def _check_fits(unit, stage, part):
	same_route = frappe.db.get_value("Process Route", part.route, "route_name") == frappe.db.get_value(
		"Process Route", unit.route, "route_name"
	)
	expected = {row.branch_name for row in routes.joining(unit.route, stage.operation, routes.unit_bom(unit))}
	if not same_route or part.branch not in expected:
		frappe.throw(
			_("Part {0} ({1}) does not join at stage {2}").format(part.name, part.branch, stage.stage_name)
		)
	if part.branch not in missing(unit, stage):
		frappe.throw(_("Unit {0} already has its part {1}").format(unit.name, part.branch))
	if part.company != unit.company:
		frappe.throw(_("Part {0} belongs to another company").format(part.name))
	if part.work_order != unit.work_order and (
		_make_up(part.route, part.branch, routes.unit_bom(part))
		!= _make_up(unit.route, part.branch, routes.unit_bom(unit))
	):
		frappe.throw(
			_("Part {0} was made for Work Order {1}, its components differ from Work Order {2}").format(
				part.name, part.work_order, unit.work_order
			)
		)


def _move_to_line(part_name, warehouse):
	from erpnext.manufacturing.flow import stock

	part = frappe.get_doc("Production Unit", part_name)
	stray = [row for row in part.components if row.warehouse and row.warehouse != warehouse]
	stock.move_components(
		part, stray, warehouse, _("Unit {0}: moved to the line of the product").format(part_name)
	)
	if stray:
		part.save(ignore_permissions=True)


def join(unit, stage, part_name, warehouse):
	part = frappe.get_doc("Production Unit", part_name, for_update=True)
	if part.status != "Ready":
		frappe.throw(_("Part {0} is not ready").format(part_name))
	_check_fits(unit, stage, part)
	[_move_to_line(name, warehouse) for name in [part_name, *descendants(part_name)]]
	part.reload()
	part.update({"status": "Merged", "merged_into": unit.name})
	part.save(ignore_permissions=True)
	unit.add_comment("Info", _("Part {0} installed: {1}").format(part_name, part.branch))


def detach(unit, part_name, status):
	part = frappe.get_doc("Production Unit", part_name, for_update=True)
	if part.merged_into != unit.name:
		frappe.throw(_("{0} is not a part of unit {1}").format(part_name, unit.name))
	if unit.stock_entry:
		frappe.throw(_("Unit {0} is already in stock, its parts cannot be removed").format(unit.name))
	part.update({"status": status, "merged_into": None})
	part.save(ignore_permissions=True)
	unit.add_comment("Info", _("Part {0} removed: {1}").format(part_name, part.branch))
	return part
