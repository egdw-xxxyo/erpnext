import frappe
from frappe import _

from erpnext.manufacturing.flow import engine, parts, requirements, stock

HOOK = {
	"label": "Оприбуткувати виріб",
	"events": ["After Pass"],
	"description": "Після завершення етапу оприбутковує готовий виріб на склад (Manufacture). "
	"Перед цим перевіряє, що всі частини приєднані і всі компоненти встановлені, видає серійний номер, "
	"якщо його ще немає. На цьому етапі списуються всі рядки норми, що не належать жодній "
	"операції. У маршруті може бути лише один такий хук, і лише на основній лінії.",
}


def run(e):
	unit = e.unit
	if unit.stock_entry:
		return None
	parts.check_assembled(unit)
	requirements.check_installed(unit)
	note = None
	if not unit.serial_no:
		unit.serial_no = stock.new_serial(unit.item_code, unit.work_order, unit.name)
		inspection = engine.latest_inspection(unit)
		if inspection:
			frappe.db.set_value("Quality Inspection", inspection, "item_serial_no", unit.serial_no)
		note = _("Serial number: {0}").format(unit.serial_no)
	unit.stock_entry = stock.manufacture(
		unit, unit.serial_no, engine.wip(unit), quality_inspection=engine.latest_inspection(unit)
	)
	return note
