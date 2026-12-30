import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from erpnext.manufacturing.flow import buttons, engine, requirements, stock


def stage_items(unit):
	row = engine.open_row(unit)
	return (
		[
			{
				"item_code": item.item_code,
				"item_name": item.item_name,
				"uom": item.uom,
				"scan": bool(requirements._item(item.item_code).has_serial_no),
			}
			for item in requirements._stage_rows(unit, row.stage_no)
		]
		if row
		else []
	)


def _held_batch(unit, item_code):
	return next(
		(row.batch_no for row in reversed(unit.components) if row.item_code == item_code and row.batch_no),
		None,
	)


def _oldest_batch(unit, item_code, qty):
	from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import get_auto_batch_nos

	found = get_auto_batch_nos(
		frappe._dict(
			item_code=item_code,
			warehouse=requirements.needed_warehouse(unit, item_code),
			qty=qty,
			based_on="FIFO",
		)
	)
	return next((row.batch_no for row in found if flt(row.qty) >= flt(qty)), None)


def _from_serial(unit, doc, qty):
	if not doc.warehouse:
		frappe.throw(_("Serial No {0} is not in stock").format(doc.name))
	return frappe._dict(item_code=doc.item_code, serial_no=doc.name, qty=1, warehouse=doc.warehouse)


def _from_batch(unit, item_code, batch_no, qty):
	return frappe._dict(
		item_code=item_code,
		batch_no=batch_no,
		qty=qty,
		warehouse=requirements.needed_warehouse(unit, item_code),
	)


def _from_item(unit, item_code, qty):
	item = requirements._item(item_code)
	if item.has_serial_no:
		frappe.throw(_("{0} has serial numbers: scan the serial number of the unfit part").format(item_code))
	if item.has_batch_no:
		batch_no = _held_batch(unit, item_code) or _oldest_batch(unit, item_code, qty)
		if not batch_no:
			frappe.throw(_("{0} is tracked by batch: scan the batch of the unfit part").format(item_code))
		return _from_batch(unit, item_code, batch_no, qty)
	return frappe._dict(
		item_code=item_code, qty=qty, warehouse=requirements.needed_warehouse(unit, item_code)
	)


def part_of(unit, scan_type, doc, qty):
	if scan_type == "serial_no":
		return _from_serial(unit, doc, qty)
	if scan_type == "batch":
		return _from_batch(unit, doc.item, doc.name, qty)
	if scan_type == "item":
		return _from_item(unit, doc.name, qty)
	frappe.throw(_("Scan or choose the unfit part"))


def write_off(unit, row, scanned, qty, employee, workplace):
	qty = flt(qty) or 1
	if qty <= 0:
		frappe.throw(_("Quantity must be greater than zero"))
	if not scanned:
		frappe.throw(_("Scan or choose the unfit part"))
	part = part_of(unit, scanned.scan_type, scanned.doc, qty)
	part.uom = requirements._item(part.item_code).stock_uom
	entry = stock.issue_components(
		unit,
		[part],
		_("Unit {0}: unfit part written off at stage {1}").format(unit.name, row.stage_name),
	)
	unit.append(
		"nonconforming",
		{
			**{key: part.get(key) for key in ("item_code", "qty", "uom", "serial_no", "batch_no")},
			"warehouse": frappe.db.get_value("Stock Entry Detail", {"parent": entry}, "s_warehouse"),
			"stage_no": row.stage_no,
			"stage_name": row.stage_name,
			"employee": employee,
			"workplace": workplace,
			"stock_entry": entry,
			"added_on": now_datetime(),
		},
	)
	return _("Written off as unfit: {0} {1}").format(
		part.item_code,
		part.serial_no or " ".join(text for text in [part.batch_no, f"× {flt(part.qty):g}"] if text),
	)


def written_off(unit):
	return [
		{
			"item_code": row.item_code,
			"item_name": row.item_name,
			"qty": flt(row.qty),
			"uom": row.uom,
			"serial_no": row.serial_no,
			"batch_no": row.batch_no,
			"stage_name": row.stage_name,
			"employee_name": row.employee_name,
		}
		for row in unit.get("nonconforming") or []
	]


def on_stage(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	return {"items": stage_items(unit), "written_off": written_off(unit)}


def session_panel(session):
	unit_name = session.linked("Production Unit")
	button = buttons.in_session(session.context) if session.state == buttons.STATE else None
	if not button or button.asks != buttons.PART or not unit_name:
		return {}
	return {
		"button_part": {
			"title": button.name,
			"prompt": buttons.prompt(button),
			"confirm_label": buttons.confirm_label(button),
			"quantity_label": buttons.quantity_label(button),
			**on_stage(unit_name),
		}
	}
