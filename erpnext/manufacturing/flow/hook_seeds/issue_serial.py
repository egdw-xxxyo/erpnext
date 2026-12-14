import frappe
from frappe import _

from erpnext.manufacturing.flow import engine, stock

HOOK = {
	"label": "Видати серійний номер",
	"events": ["After Pass"],
	"description": "Після завершення етапу видає виробу серійний номер із серії номенклатури, "
	"якщо його ще немає. Останній замір якості отримує цей серійний номер.",
}


def run(e):
	unit = e.unit
	if unit.serial_no:
		return None
	unit.serial_no = stock.new_serial(unit.item_code, unit.work_order, unit.name)
	inspection = engine.latest_inspection(unit)
	if inspection:
		frappe.db.set_value("Quality Inspection", inspection, "item_serial_no", unit.serial_no)
	return _("Serial number: {0}").format(unit.serial_no)
