import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.flow import components, engine, parts, requirements, routes, stock
from erpnext.manufacturing.flow.returns import can_return


def _repair_row(unit):
	return next((row for row in reversed(unit.stages) if row.result == "Repair"), None)


def _under_repair(unit_name, note):
	if not can_return():
		frappe.throw(
			_("Only the warehouse head or the production manager can decide on a unit under repair"),
			frappe.PermissionError,
		)
	if not (note or "").strip():
		frappe.throw(_("Describe the repair"))
	unit = frappe.get_doc("Production Unit", unit_name, for_update=True)
	if unit.status != "Under Repair":
		frappe.throw(_("Unit {0} is not under repair").format(unit_name))
	target = components.rewinding_onto(unit_name)
	if target:
		frappe.throw(_("Unit {0} is being rewound onto unit {1}").format(unit_name, target))
	return unit


def _close(unit, note, decision, **values):
	note = note.strip()
	row = _repair_row(unit)
	if row:
		row.reason = "; ".join(part for part in [row.reason, note] if part)
	unit.update({"repair_note": note, "was_repaired": 1, **values})
	unit.save(ignore_permissions=True)
	unit.add_comment("Info", f"{decision}: {frappe.utils.escape_html(note)}")
	return unit.name


@frappe.whitelist()
def stages(unit_name: str):
	frappe.has_permission("Production Unit", "read", unit_name, throw=True)
	unit = frappe.get_doc("Production Unit", unit_name)
	return [
		{"value": row.idx, "label": f"{number}. {row.stage_name}"}
		for number, row in enumerate(routes.unit_path(unit), 1)
	]


@frappe.whitelist()
def unit_parts(unit_name: str):
	frappe.has_permission("Production Unit", "read", unit_name, throw=True)
	return [
		{"value": name, "label": f"{name} · {frappe.db.get_value('Production Unit', name, 'branch')}"}
		for name in parts.of(unit_name)
	]


@frappe.whitelist()
@engine.atomic
def return_to_stage(unit_name: str, stage_no: int | str, note: str):
	unit = _under_repair(unit_name, note)
	stage_no = cint(stage_no)
	stage = next((row for row in routes.unit_path(unit) if row.idx == stage_no), None)
	if not stage:
		frappe.throw(_("Choose the stage to return the unit to"))
	return _close(
		unit,
		note,
		_("Returned from repair to stage {0}").format(stage.stage_name),
		status=engine.working_status(unit),
		next_stage=stage_no,
		current_operation=stage.operation,
	)


@frappe.whitelist()
@engine.atomic
def detach_part(unit_name: str, part: str, note: str):
	unit = _under_repair(unit_name, note)
	taken = parts.detach(unit, part, "Under Repair")
	taken.update({"repair_note": note.strip()})
	taken.save(ignore_permissions=True)
	return taken.name


def _scrap_part(name, remarks):
	part = frappe.get_doc("Production Unit", name)
	stock.issue_components(part, engine.in_stock(part), remarks)
	part.status = "Scrapped"
	part.save(ignore_permissions=True)


def discard(unit, remarks):
	if unit.stock_entry:
		stock.issue_serial(unit, stock.serial_warehouse(unit.serial_no), remarks)
		return
	stock.issue_components(unit, engine.in_stock(unit), remarks)
	[_scrap_part(name, remarks) for name in parts.descendants(unit.name)]


def _home(unit, component):
	return component.source_warehouse or requirements.needed_warehouse(unit, component.item_code)


def _salvage(unit, kept):
	rows = [row for row in engine.in_stock(unit) if row.name in set(kept)]
	if unit.stock_entry and kept:
		frappe.throw(
			_("Unit {0} is already in stock as a product: its parts cannot be returned").format(unit.name)
		)
	if len(rows) != len(set(kept)):
		frappe.throw(_("Some of the chosen components are no longer on the unit"))
	remarks = _("Unit {0} scrapped: surviving components returned to stock").format(unit.name)
	for home in dict.fromkeys(_home(unit, row) for row in rows):
		mine = [row for row in rows if _home(unit, row) == home]
		stock.move_components(unit, mine, home, remarks)
		[row.update({"warehouse": None, "returned": 1, "returned_to": home}) for row in mine]
	return rows


@frappe.whitelist()
def salvageable(unit_name: str):
	frappe.has_permission("Production Unit", "read", unit_name, throw=True)
	unit = frappe.get_doc("Production Unit", unit_name)
	if unit.stock_entry:
		return []
	return [
		{
			"name": row.name,
			"item_code": row.item_code,
			"item_name": frappe.get_cached_value("Item", row.item_code, "item_name"),
			"serial_no": row.serial_no,
			"batch_no": row.batch_no,
			"qty": flt(row.qty),
			"uom": row.uom,
			"stage_no": row.stage_no,
			"to": row.source_warehouse or requirements.source_warehouse(unit, row.item_code),
		}
		for row in engine.in_stock(unit)
	]


@frappe.whitelist()
@engine.atomic
def scrap(unit_name: str, note: str, keep: str | list | None = None):
	unit = _under_repair(unit_name, note)
	kept = json.loads(keep) if isinstance(keep, str) and keep else keep or []
	saved = _salvage(unit, kept)
	discard(unit, _("Unit {0} scrapped from repair").format(unit_name))
	if saved:
		unit.add_comment(
			"Info",
			_("Returned to stock: {0}").format(
				", ".join(
					row.serial_no or row.batch_no or f"{row.item_code} × {flt(row.qty):g}" for row in saved
				)
			),
		)
	return _close(unit, note, _("Scrapped"), status="Scrapped", next_stage=0)
