from functools import reduce

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import actions, engine, marking, parts, requirements, routes, stock


def _excluded(unit):
	line = frappe.db.get_value(
		"Production Line", unit.production_line, ["wip_warehouse", "reject_warehouse"], as_dict=True
	)
	return {warehouse for warehouse in (line or {}).values() if warehouse}


def _serial(code, unit):
	serial = frappe.db.get_value("Serial No", code, ["name", "item_code", "warehouse"], as_dict=True)
	if not serial:
		return None
	if frappe.db.exists("Production Unit Component", {"serial_no": serial.name, "warehouse": ("is", "set")}):
		frappe.throw(_("Serial No {0} is already installed in another unit").format(serial.name))
	if not serial.warehouse or serial.warehouse in _excluded(unit):
		frappe.throw(_("Serial No {0} is not in stock").format(serial.name))
	return {"item_code": serial.item_code, "serial_no": serial.name, "qty": 1, "warehouse": serial.warehouse}


def held_qty(batch_no, warehouse):
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Production Unit Component",
			filters={"batch_no": batch_no, "warehouse": warehouse, "reserved": 1},
			pluck="qty",
		)
	)


def rewinding_onto(unit_name):
	return frappe.db.get_value(
		"Production Unit Component", {"rewound_from": unit_name, "reserved": 1}, "parent"
	)


def _batch_stock(batch_no, item_code):
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	return [
		(row.get("warehouse"), flt(flt(row.get("qty")) - held_qty(batch_no, row.get("warehouse")), 6))
		for row in get_batch_qty(batch_no=batch_no, item_code=item_code) or []
		if flt(row.get("qty")) > 0
	]


def _batch_warehouse(batch_no, item_code, unit, qty, loaded=0):
	excluded = _excluded(unit)
	stock_rows = _batch_stock(batch_no, item_code)
	free = [(warehouse, left) for warehouse, left in stock_rows if warehouse not in excluded]
	where = ", ".join(f"{warehouse} ({left:g})" for warehouse, left in stock_rows)
	if not free:
		frappe.throw(
			_("Batch {0} lies only in production or reject warehouses: {1}").format(batch_no, where)
			if stock_rows
			else _("Batch {0} is not in stock").format(batch_no)
		)
	if len(free) > 1:
		frappe.throw(_("Batch {0} lies in several warehouses: {1}. Move it to one").format(batch_no, where))
	warehouse, stocked = free[0]
	left = flt(stocked - loaded, 6)
	if left < qty:
		frappe.throw(
			_("Batch {0} has {1} left in {2}, the stage needs {3}").format(
				batch_no, f"{left:g}", warehouse, f"{qty:g}"
			)
		)
	return warehouse


def repair_unit(code):
	name = frappe.db.exists("Production Unit", code) or frappe.db.get_value(
		"Serial No", code, "production_unit"
	)
	return name if name and frappe.db.get_value("Production Unit", name, "status") == "Under Repair" else None


def was_rewound(unit, stage_no):
	material = [c for c in unit.components if c.stage_no == stage_no and c.batch_no]
	runs = [row for row in unit.stages if row.stage_no == stage_no and row.result != "Cancelled"]
	return bool(material) and (len(runs) > 1 or any(c.rewound_from for c in material))


def _rewound(code, unit):
	source = repair_unit(code)
	if not source:
		return None
	if source == unit.name:
		frappe.throw(_("Unit {0} cannot be rewound onto itself").format(source))
	target = rewinding_onto(source)
	if target:
		frappe.throw(_("Unit {0} is being rewound onto unit {1}").format(source, target))
	rows = frappe.get_all(
		"Production Unit Component",
		filters={"parent": source, "warehouse": ("is", "set"), "batch_no": ("is", "set"), "qty": (">", 0)},
		fields=["name", "item_code", "batch_no", "qty", "warehouse", "rewound_from", "stage_no"],
		order_by="idx asc",
	)
	if not rows:
		frappe.throw(_("Unit {0} under repair has no material left to rewind").format(source))
	row = rows[0]
	return {
		"item_code": row.item_code,
		"batch_no": row.batch_no,
		"qty": row.qty,
		"available": row.qty,
		"warehouse": row.warehouse,
		"rewound_row": row.name,
		"rewound_from": source,
	}


def _batch(code, unit):
	item_code = frappe.db.get_value("Batch", code, "item")
	return item_code and {"item_code": item_code, "batch_no": code}


def _item(code, unit):
	item_code = frappe.db.get_value("Item Barcode", {"barcode": code}, "parent") or (
		frappe.db.exists("Item", code) and code
	)
	return item_code and {"item_code": item_code}


RESOLVERS = (_rewound, _serial, _batch, _item)


def resolve(code, unit):
	code = (code or "").strip()
	found = next((part for part in (resolver(code, unit) for resolver in RESOLVERS) if part), None)
	if not found:
		frappe.throw(_("{0} is not a serial number, batch or item").format(code))
	return found


def _loaded(taken, batch_no):
	return sum(flt(c["qty"]) for c in taken if batch_no and c.get("batch_no") == batch_no)


def _complete(found, unit, need, each=False, taken=()):
	if found.get("rewound_from"):
		available = found.pop("available")
		return {**found, "qty": min(flt(found["qty"]), flt(available), need)}
	if found.get("serial_no"):
		return found
	if frappe.db.get_value("Item", found["item_code"], "has_serial_no"):
		frappe.throw(_("Item {0} is serialized: scan the serial number").format(found["item_code"]))
	qty = flt(found.get("qty")) or (min(need, 1) if each else need)
	if found.get("batch_no"):
		return {
			**found,
			"qty": qty,
			"warehouse": _batch_warehouse(
				found["batch_no"], found["item_code"], unit, qty, _loaded(taken, found["batch_no"])
			),
		}
	if frappe.db.get_value("Item", found["item_code"], "has_batch_no"):
		frappe.throw(_("Item {0} is batch tracked: scan the batch").format(found["item_code"]))
	warehouse = requirements.source_warehouse(unit, found["item_code"])
	if not warehouse:
		frappe.throw(
			_("Work Order {0} has no source warehouse for {1}").format(unit.work_order, found["item_code"])
		)
	return {**found, "qty": qty, "warehouse": warehouse}


def _checked(component, unit, stage_no):
	found = actions.run(
		actions.COMPONENT, unit, routes.stage(unit.route, stage_no), component=frappe._dict(component)
	)
	return reduce(lambda done, extra: {**done, **extra}, found, component)


def plan(unit, stage_no, code, qty=None, taken=()):
	found = {**resolve(code, unit), **({"qty": flt(qty)} if flt(qty) else {})}
	wanted = next(
		(row for row in requirements.required(unit, stage_no) if row.item_code == found["item_code"]),
		None,
	)
	if not wanted:
		frappe.throw(_("Item {0} is not installed at stage {1}").format(found["item_code"], stage_no))
	need = (
		flt(wanted.qty, 6)
		- requirements.installed(unit, stage_no, found["item_code"])
		- sum(flt(c["qty"]) for c in taken if c["item_code"] == found["item_code"])
	)
	if need <= 0:
		frappe.throw(
			_("Item {0} is already fully installed at stage {1}").format(found["item_code"], stage_no)
		)
	component = _complete(found, unit, need, wanted.each, taken)
	if flt(component["qty"]) > need:
		frappe.throw(
			_("Only {0} more of {1} is needed at stage {2}").format(need, found["item_code"], stage_no)
		)
	return _checked({**component, "source_warehouse": component["warehouse"]}, unit, stage_no)


def prepare(unit, stage_no, codes):
	base = marking.base_components(unit, stage_no) if unit.status == "Free" and not unit.branch else []
	return reduce(lambda taken, code: [*taken, plan(unit, stage_no, code, taken=taken)], codes or (), base)


def short(unit, stage_no, taken=()):
	return [
		{
			**row,
			"installed": row["installed"]
			+ sum(flt(c["qty"]) for c in taken if c["item_code"] == row["item_code"]),
		}
		for row in requirements.progress(unit, stage_no)
	]


def _planned_unit(unit_name, workplace, work_order):
	unit = frappe.get_doc("Production Unit", unit_name)
	if unit.status != "Free":
		engine.check_workable(unit)
		return unit, routes.workplace_stage(unit.route, workplace, unit.next_stage, unit_name)
	wo, route, stage = engine.first_stage(work_order, workplace, unit_name)
	unit.update(
		{
			"route": route,
			"branch": stage.branch,
			"work_order": wo.name,
			"production_line": wo.production_line,
		}
	)
	return unit, stage


def ahead(unit_name, workplace, work_order=None, codes=()):
	unit, stage = _planned_unit(unit_name, workplace, work_order)
	taken = prepare(unit, stage.idx, codes)
	return {
		"stage": stage,
		"components": taken,
		"short": [r for r in short(unit, stage.idx, taken) if r["installed"] < r["required"]],
	}


@engine.atomic
def start(unit_name, workplace, employee, work_order=None, workstation=None, codes=()):
	taken = ahead(unit_name, workplace, work_order, codes)["components"]
	if frappe.db.get_value("Production Unit", unit_name, "status") == "Free":
		return engine.start_unit(unit_name, work_order, workplace, employee, workstation, components=taken)
	return engine.start_stage(unit_name, workplace, employee, workstation, components=taken)


@engine.atomic
def bind(unit_name, code, qty=None):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	if not row:
		frappe.throw(_("Unit {0} has no stage in progress").format(unit_name))
	part = parts.ready_unit((code or "").strip())
	if part:
		parts.join(unit, routes.stage(unit.route, row.stage_no), part, engine.wip(unit))
		return frappe.get_doc("Production Unit", unit_name)
	engine.add_components(unit, [plan(unit, row.stage_no, code, qty)], row.stage_no)
	return frappe.get_doc("Production Unit", unit_name)


@engine.atomic
def unbind(unit_name, component_row):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	component = next((c for c in unit.components if c.name == component_row), None)
	if not row or not component or component.stage_no != row.stage_no:
		frappe.throw(_("Only a component of the stage in progress can be removed"))
	if not component.warehouse or not component.source_warehouse:
		frappe.throw(_("Component {0} can no longer be removed").format(component.item_code))
	if not component.reserved:
		stock.move_components(
			unit,
			[component],
			component.source_warehouse,
			_("Unit {0}: component removed at stage {1}").format(unit.name, row.stage_name),
		)
	unit.remove(component)
	unit.material_qty = engine.material_qty(unit)
	unit.save(ignore_permissions=True)
	return unit


@engine.atomic
def take_out(unit_name, part_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	operation = row and routes.joining(unit.route, row.operation, routes.unit_bom(unit))
	branch = frappe.db.get_value("Production Unit", part_name, "branch")
	if branch not in {b.branch_name for b in operation or ()}:
		frappe.throw(_("Only a component of the stage in progress can be removed"))
	parts.detach(unit, part_name, "Ready")
	return unit
