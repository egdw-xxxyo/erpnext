import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.flow import parts


def _submit(doc):
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return doc.name


def _component_row(component, **warehouses):
	return {
		"item_code": component.item_code,
		"qty": flt(component.qty),
		"batch_no": component.batch_no,
		"serial_no": component.serial_no,
		"use_serial_batch_fields": 1,
		**warehouses,
	}


def _entry(purpose, company, rows, remarks):
	return frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": purpose,
			"purpose": purpose,
			"company": company,
			"items": rows,
			"remarks": remarks,
		}
	)


def _company(unit):
	return frappe.db.get_value("Work Order", unit.work_order, "company")


def move_components(unit, components, target, remarks):
	if not components:
		return None
	name = _submit(
		_entry(
			"Material Transfer",
			_company(unit),
			[_component_row(c, s_warehouse=c.warehouse, t_warehouse=target) for c in components],
			remarks,
		)
	)
	[c.update({"warehouse": target}) for c in components]
	return name


def return_part(unit, component, qty, remarks):
	part = frappe._dict({**component.as_dict(), "qty": qty})
	name = _submit(
		_entry(
			"Material Transfer",
			_company(unit),
			[_component_row(part, s_warehouse=component.warehouse, t_warehouse=component.source_warehouse)],
			remarks,
		)
	)
	component.qty = flt(component.qty) - flt(qty)
	component.warehouse = component.warehouse if component.qty > 0 else None
	return name


def issue_components(unit, components, remarks):
	if not components:
		return None
	name = _submit(
		_entry(
			"Material Issue",
			_company(unit),
			[_component_row(c, s_warehouse=c.warehouse) for c in components],
			remarks,
		)
	)
	[c.update({"warehouse": None}) for c in components]
	return name


def new_serial(item_code, work_order, unit):
	from erpnext.stock.doctype.serial_no.serial_no import get_available_serial_nos

	series = frappe.db.get_value("Item", item_code, "serial_no_series")
	if not series:
		frappe.throw(_("Item {0} has no serial number series").format(item_code))
	serial = frappe.get_doc(
		{
			"doctype": "Serial No",
			"serial_no": get_available_serial_nos(series, 1)[0],
			"item_code": item_code,
			"work_order": work_order,
			"status": "Inactive",
			"production_unit": unit,
		}
	)
	serial.flags.ignore_permissions = True
	serial.insert()
	return serial.name


def _expanded(row, components, wip_warehouse):
	if len(components) == 1:
		row.update(_component_row(components[0], s_warehouse=wip_warehouse))
		return [row]
	base = row.as_dict(no_default_fields=True)
	return [{**base, **_component_row(c, s_warehouse=wip_warehouse)} for c in components]


def _untracked(rows, components):
	if len(rows) == 1:
		return []
	left = flt(sum(flt(row.qty) for row in rows) - sum(flt(c.qty) for c in components), 6)
	if left <= 0:
		return []
	rows[-1].update({"qty": left, "transfer_qty": left * flt(rows[-1].conversion_factor or 1)})
	return [rows[-1]]


def _consumed(rows, components, wip_warehouse):
	if not components:
		return rows
	untracked = _untracked(rows, components)
	return [*_expanded(rows[0], components, wip_warehouse), *untracked]


def _manufacture_rows(rows, tracked, serial_no, quality_inspection, wip_warehouse):
	finished = [row for row in rows if row.is_finished_item]
	[row.update(_finished(serial_no, quality_inspection)) for row in finished]
	materials = [row for row in rows if not row.is_finished_item]
	return [
		*(
			row
			for item_code in dict.fromkeys(row.item_code for row in materials)
			for row in _consumed(
				[m for m in materials if m.item_code == item_code],
				[c for c in tracked if c.item_code == item_code],
				wip_warehouse,
			)
		),
		*finished,
	]


def manufacture(unit, serial_no, wip_warehouse, quality_inspection=None):
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

	se = frappe.get_doc(make_stock_entry(unit.work_order, "Manufacture", qty=1))
	joined = [frappe.get_doc("Production Unit", name) for name in parts.descendants(unit.name)]
	tracked = [c for doc in [unit, *joined] for c in doc.components if c.warehouse == wip_warehouse]
	if tracked and se.use_multi_level_bom:
		se.use_multi_level_bom = 0
		se.set("items", [])
		se.get_items()
	rows = _manufacture_rows(se.items, tracked, serial_no, quality_inspection, wip_warehouse)
	se.set("items", rows)
	name = _submit(se)
	[c.update({"warehouse": None}) for c in tracked]
	[doc.save(ignore_permissions=True) for doc in joined]
	return name


def _finished(serial_no, quality_inspection):
	return {
		"serial_no": serial_no,
		"use_serial_batch_fields": 1,
		"serial_and_batch_bundle": None,
		"quality_inspection": quality_inspection,
	}


def serial_warehouse(serial_no):
	return frappe.db.get_value("Serial No", serial_no, "warehouse")


def _serial_row(serial_no, **warehouses):
	return {
		"item_code": frappe.db.get_value("Serial No", serial_no, "item_code"),
		"qty": 1,
		"serial_no": serial_no,
		"use_serial_batch_fields": 1,
		**warehouses,
	}


def move_serial(unit, source, target, remarks):
	return _submit(
		_entry(
			"Material Transfer",
			_company(unit),
			[_serial_row(unit.serial_no, s_warehouse=source, t_warehouse=target)],
			remarks,
		)
	)


def issue_serial(unit, source, remarks):
	return _submit(
		_entry("Material Issue", _company(unit), [_serial_row(unit.serial_no, s_warehouse=source)], remarks)
	)
