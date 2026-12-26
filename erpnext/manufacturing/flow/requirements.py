import frappe
from frappe import _
from frappe.utils import flt
from frappe.utils.caching import request_cache

from erpnext.manufacturing.flow import actions, routes

ITEM_FIELDS = ("item_name", "stock_uom", "has_serial_no", "has_batch_no")
FLAGS = {"scan": "scan_at_stage", "blank": "flow_blank", "each": "scan_each_piece"}


@request_cache
def _item(item_code):
	return frappe.get_cached_value("Item", item_code, ITEM_FIELDS, as_dict=True) or frappe._dict()


def _per_unit(rows, total):
	keys = list(dict.fromkeys((row.item_code, row.operation) for row in rows))
	return tuple(
		(
			code,
			operation,
			sum(flt(row.stock_qty) for row in same) / total,
			frozenset(flag for row in same for flag, field in FLAGS.items() if row.get(field)),
		)
		for code, operation in keys
		for same in [[row for row in rows if (row.item_code, row.operation) == (code, operation)]]
	)


@request_cache
def work_order_items(work_order):
	return bom_items(frappe.db.get_value("Work Order", work_order, "bom_no"))


@request_cache
def bom_items(bom):
	total = flt(frappe.db.get_value("BOM", bom, "quantity")) or 1
	operations = frappe.get_all(
		"BOM Operation", filters={"parent": bom, "parenttype": "BOM"}, pluck="operation"
	)
	only = operations[0] if len(operations) == 1 else None
	rows = frappe.get_all(
		"BOM Item",
		filters={"parent": bom, "parenttype": "BOM"},
		fields=["item_code", "operation", "stock_qty", *FLAGS.values()],
		order_by="idx asc",
	)
	return _per_unit([row.update({"operation": row.operation or only}) for row in rows], total)


def _stages_of(route, operation):
	return [row.idx for row in routes.route_doc(route).stages if operation and row.operation == operation]


def layout(route, items):
	return [
		frappe._dict(
			{
				"item_code": code,
				"item_name": _item(code).item_name,
				"operation": operation,
				"qty": qty,
				"uom": _item(code).stock_uom,
				"has_serial_no": _item(code).has_serial_no,
				"has_batch_no": _item(code).has_batch_no,
				"scan": "scan" in flags,
				"blank": "blank" in flags,
				"each": bool({"scan", "each"} <= flags and _item(code).has_batch_no),
				"stage_no": stages[0] if len(stages) == 1 else None,
				"matched": len(stages),
			}
		)
		for code, operation, qty, flags in items
		for stages in [_stages_of(route, operation)]
	]


def blank_branches(route):
	return [row for row in routes.route_doc(route).branches if row.tracks == "Blank"]


def _blanks_of(route, branch, bom):
	return [
		row.item_code
		for row in layout(route, bom_items(bom))
		if row.blank and row.operation == branch.merge_operation
	]


def blanks(route, bom):
	return list(dict.fromkeys(code for row in blank_branches(route) for code in _blanks_of(route, row, bom)))


def stock_stage(route):
	operations = {hook.operation for hook in actions.hooks_of(route, action=actions.ENTER_STOCK)}
	return next((row.idx for row in routes.route_doc(route).stages if row.operation in operations), None)


def _after_stock(route, stage_no):
	entry = stock_stage(route)
	if not entry or not stage_no:
		return False
	stage = routes.lands_at(route, routes.stage(route, stage_no))
	return stage.idx > entry and not stage.branch


def _unknown_operations(route, bom):
	known = {row.operation for row in routes.route_doc(route).stages}
	return sorted(routes.bom_operations(bom) - known)


def _counted(route, row):
	return bool(routes.counted_branch(route, routes.stage(route, row.stage_no)))


def problems(route, bom):
	from erpnext.manufacturing.flow import counted as counted_parts

	rows = layout(route, bom_items(bom))
	entry = stock_stage(route)
	late = [row for row in rows if _after_stock(route, row.stage_no)]
	split = [row for row in rows if row.stage_no and row.has_serial_no and flt(row.qty) % 1]
	counted = [row for row in rows if row.stage_no and _counted(route, row)]
	joins = {branch.merge_operation for branch in blank_branches(route)}
	unmarked = [row.branch_name for row in blank_branches(route) if not _blanks_of(route, row, bom)]
	stock_operation = entry and routes.stage(route, entry).operation
	unknown = _unknown_operations(route, bom)
	return [
		*counted_parts.problems(route, bom),
		*(
			_("Operation {0} of the bill of materials is not a stage of the route").format(operation)
			for operation in unknown
		),
		*(
			_("The bill of materials has no part to mark for branch {0}").format(branch)
			for branch in unmarked
		),
		*(
			[
				_("The bill of materials has no operation {0}, where the unit enters stock").format(
					stock_operation
				)
			]
			if stock_operation
			and routes.bom_operations(bom)
			and stock_operation not in routes.bom_operations(bom)
			else []
		),
		*(
			_("{0}: operation {1} is not a stage of the route").format(row.item_code, row.operation)
			for row in rows
			if row.operation and not row.matched and row.operation not in unknown
		),
		*(
			_("{0}: operation {1} is on several stages, the stage is ambiguous").format(
				row.item_code, row.operation
			)
			for row in rows
			if row.matched > 1
		),
		*(
			_("{0} is installed at stage {1}, after the unit enters stock at stage {2}").format(
				row.item_code, row.stage_no, entry
			)
			for row in late
		),
		*(
			_("{0} is serialized but needs {1} per unit").format(row.item_code, flt(row.qty, 6))
			for row in split
		),
		*(
			_("{0}: «Scan Each Piece» needs a whole quantity, the bill of materials has {1}").format(
				row.item_code, flt(row.qty, 6)
			)
			for row in rows
			if row.each and flt(row.qty, 6) % 1
		),
		*(
			_("{0} has serial numbers or batches: tick «Scan at Stage» in the bill of materials").format(
				row.item_code
			)
			for row in rows
			if row.stage_no
			and row not in counted
			and not row.scan
			and not row.blank
			and (row.has_serial_no or row.has_batch_no)
		),
		*(
			_(
				"{0} has serial numbers or batches, but branch {1} only counts pieces: use a branch with numbers"
			).format(row.item_code, routes.stage(route, row.stage_no).branch)
			for row in counted
			if row.has_serial_no or row.has_batch_no
		),
		*(
			_("{0}: «Scan at Stage» is only for serial or batch parts").format(row.item_code)
			for row in rows
			if row.scan and not row.has_serial_no and not row.has_batch_no
		),
		*(
			_("{0}: a blank is one piece without serial numbers or batches").format(row.item_code)
			for row in rows
			if row.blank and (row.scan or row.has_serial_no or row.has_batch_no or flt(row.qty) != 1)
		),
		*(
			_("{0}: a blank at operation {1}, but no blank branch joins there").format(
				row.item_code, row.operation
			)
			for row in rows
			if row.blank and row.operation not in joins
		),
	]


def source_warehouse(unit, item_code):
	return frappe.db.get_value(
		"Work Order Item", {"parent": unit.work_order, "item_code": item_code}, "source_warehouse"
	) or frappe.db.get_value("Work Order", unit.work_order, "source_warehouse")


def check_layout(route, bom):
	found = problems(route, bom)
	if found:
		frappe.throw(
			_("Route {0} does not fit the bill of materials:").format(route) + "<br>" + "<br>".join(found)
		)


def required(unit, stage_no):
	return [row for row in _stage_rows(unit, stage_no) if row.scan]


def _stage_rows(unit, stage_no):
	return [row for row in layout(unit.route, work_order_items(unit.work_order)) if row.stage_no == stage_no]


def _consumed_at(unit, stage_no):
	stage = routes.stage(unit.route, stage_no)
	return [stage_no, *(row.idx for row in routes.carried(unit.route, stage, routes.unit_bom(unit)))]


def unscanned(unit, stage_no):
	return [
		{
			"stage_no": number,
			"item_code": row.item_code,
			"qty": left,
			"warehouse": warehouse,
			"source_warehouse": warehouse,
		}
		for number in _consumed_at(unit, stage_no)
		for row in _stage_rows(unit, number)
		if not row.scan
		for left in [flt(flt(row.qty) - installed(unit, number, row.item_code), 6)]
		if left > 0
		for warehouse in [needed_warehouse(unit, row.item_code)]
	]


def needed_warehouse(unit, item_code):
	warehouse = source_warehouse(unit, item_code)
	if not warehouse:
		frappe.throw(_("Work Order {0} has no source warehouse for {1}").format(unit.work_order, item_code))
	return warehouse


def installed(unit, stage_no, item_code):
	return sum(
		flt(row.qty) for row in unit.components if row.stage_no == stage_no and row.item_code == item_code
	)


def progress(unit, stage_no):
	return [
		{
			"item_code": row.item_code,
			"item_name": row.item_name,
			"uom": row.uom,
			"required": flt(row.qty, 6),
			"installed": installed(unit, stage_no, row.item_code),
			"has_serial_no": row.has_serial_no,
			"has_batch_no": row.has_batch_no,
			"each": row.each,
		}
		for row in required(unit, stage_no)
	]


def missing(unit, stage_no):
	return [row for row in progress(unit, stage_no) if row["installed"] < row["required"]]


def check_complete(unit, stage):
	short = missing(unit, stage.idx)
	if short:
		frappe.throw(
			_("Install the components of stage {0} first: {1}").format(
				stage.stage_name,
				", ".join(f"{row['item_code']} {row['installed']:g}/{row['required']:g}" for row in short),
			)
		)


def check_installed(unit):
	[check_complete(unit, stage) for stage in routes.unit_path(unit)]
