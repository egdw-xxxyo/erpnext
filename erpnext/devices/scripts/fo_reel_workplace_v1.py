"""Reviewed source of truth for the `Приймання FO` and `ОТК FO` Workplace Scripts."""

RECEIVING_SCRIPT = "Приймання FO"
INSPECTION_SCRIPT = "ОТК FO"


def _main(script_name):
	return f"""
from erpnext.devices.doctype.workplace_script.workplace_script import run_state


def on_scan(e):
    return run_state("{script_name}", e, scripts=scripts)
"""


def _state_body(state):
	return f"""
from erpnext.manufacturing.fo.reel_scanner import on_scan as reel_scan


def on_scan(e):
    return reel_scan(e, "{state}")
"""


def _definition(name, states, transitions, context_fields):
	return {
		"doctype": "Workplace Script",
		"script_name": name,
		"is_active": 0,
		"script": _main(name),
		"states": [{**row, "on_enter_script": _state_body(row["state"])} for row in states],
		"transitions": [
			{"from_state": src, "event": event, "to_state": dst} for src, event, dst in transitions
		],
		"context_fields": context_fields,
	}


def receiving():
	return _definition(
		RECEIVING_SCRIPT,
		[{"state": "receiving", "label": "Приймання бобін", "is_initial": 1}],
		[
			("receiving", "бобіна", "receiving"),
			("receiving", "CMD-FO-NO-BARCODE", "receiving"),
			("receiving", "CMD-FO-SUBMIT", "receiving"),
		],
		[
			{
				"key": "purchase_order",
				"label": "Замовлення постачальнику",
				"fieldtype": "Link",
				"link_doctype": "Purchase Order",
				"link_filters": '{"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]], "supplier": "{supplier?}", "_with_items": {"has_batch_no": 1, "item_name": ["like", "%Волокно%"]}}',
				"description": "Порожньо — прямий ввід",
				"show_in_app": 1,
				"app_editable": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "supplier",
				"label": "Постачальник",
				"fieldtype": "Link",
				"link_doctype": "Supplier",
				"show_in_app": 1,
				"app_editable": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "item_code",
				"label": "Волокно",
				"fieldtype": "Link",
				"link_doctype": "Item",
				"link_filters": '{"has_batch_no": 1, "disabled": 0, "item_name": ["like", "%Волокно%"], "_in_purchase_order": "{purchase_order}"}',
				"show_in_app": 1,
				"app_editable": 1,
				"is_primary": 1,
				"keep_on_timeout": 1,
				"is_required": 1,
			},
			{
				"key": "km",
				"label": "Довжина бобіни, км",
				"fieldtype": "Float",
				"show_in_app": 1,
				"app_editable": 1,
				"is_required": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "thickness",
				"label": "Товщина волокна",
				"fieldtype": "Data",
				"description": "Як в атрибуті котушки, напр. 250 мкм",
				"show_in_app": 1,
				"app_editable": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "manufacturer",
				"label": "Виробник",
				"fieldtype": "Link",
				"link_doctype": "Manufacturer",
				"show_in_app": 1,
				"app_editable": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "printer",
				"label": "Принтер етикеток",
				"fieldtype": "Link",
				"link_doctype": "Label Printer",
				"description": "Порожньо — принтер із налаштувань FO",
				"show_in_app": 1,
				"app_editable": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "receipt",
				"label": "Прихідна накладна",
				"fieldtype": "Link",
				"link_doctype": "Purchase Receipt",
				"show_in_app": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
		],
	)


def inspection():
	return _definition(
		INSPECTION_SCRIPT,
		[
			{"state": "pick", "label": "Скан бобіни", "is_initial": 1},
			{"state": "measure", "label": "Вимірювання"},
		],
		[
			("pick", "бобіна", "measure"),
			("measure", "CMD-FO-DONE", "pick"),
			("measure", "CMD-FO-CANCEL", "pick"),
		],
		[
			{
				"key": "reel",
				"label": "Бобіна",
				"fieldtype": "Link",
				"link_doctype": "Batch",
				"show_in_app": 1,
			},
		],
	)


INVENTORY_SCRIPT = "Інвентаризація FO"

INVENTORY_MAIN = """
from erpnext.manufacturing.fo import inventory


def on_scan(e):
    return inventory.on_scan(e)


def on_measurement(e):
    return inventory.on_measurement(e)
"""


def _setting(key, label, fieldtype, **extra):
	return {
		"key": key,
		"label": label,
		"fieldtype": fieldtype,
		"show_in_app": 1,
		"app_editable": 1,
		"preserve_on_switch": 1,
		"keep_on_timeout": 1,
		**extra,
	}


def inventory():
	return {
		"doctype": "Workplace Script",
		"script_name": INVENTORY_SCRIPT,
		"is_active": 0,
		"script": INVENTORY_MAIN,
		"states": [{"state": "inventory", "label": "Інвентаризація волокна", "is_initial": 1}],
		"transitions": [
			{"from_state": "inventory", "event": event, "to_state": "inventory"}
			for event in ("бобіна", "CMD-FO-NO-BARCODE", "CMD-FO-DONE", "CMD-FO-CANCEL", "CMD-FO-SUBMIT")
		],
		"context_fields": [
			_setting(
				"item_code",
				"Волокно",
				"Link",
				link_doctype="Item",
				link_filters='{"has_batch_no": 1, "disabled": 0, "item_name": ["like", "%Волокно%"]}',
				is_required=1,
			),
			_setting("thickness", "Товщина волокна", "Data", description="Як в атрибуті, напр. 250"),
			_setting(
				"warehouse",
				"Склад волокна",
				"Link",
				link_doctype="Warehouse",
				link_filters='{"is_group": 0}',
				is_required=1,
			),
			_setting(
				"reject_warehouse",
				"Склад браку",
				"Link",
				link_doctype="Warehouse",
				link_filters='{"is_group": 0}',
				is_required=1,
			),
			_setting(
				"reason",
				"Причина утилізації",
				"Link",
				link_doctype="Disposal Reason",
				link_filters='{"disabled": 0}',
				description="Порожньо — «Довге зберігання»",
			),
			_setting("comment", "Коментар", "Data"),
			{
				"key": "keep",
				"label": "Не в утиль",
				"fieldtype": "Check",
				"show_in_app": 1,
				"app_editable": 1,
				"description": "Лише для цього шматка",
			},
			_setting("printer", "Принтер етикеток", "Link", link_doctype="Label Printer"),
			{
				"key": "piece",
				"label": "Шматок",
				"fieldtype": "Link",
				"link_doctype": "Batch",
				"show_in_app": 1,
			},
			{
				"key": "km",
				"label": "Довжина, км",
				"fieldtype": "Float",
				"show_in_app": 1,
				"app_editable": 1,
				"description": "Приходить з рефлектометра; вручну — і «Завершити етап»",
			},
			{
				"key": "receipt_entry",
				"label": "Оприбуткування",
				"fieldtype": "Link",
				"link_doctype": "Stock Entry",
				"show_in_app": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "counted",
				"label": "Пораховано шматків",
				"fieldtype": "Int",
				"show_in_app": 1,
				"preserve_on_switch": 1,
				"keep_on_timeout": 1,
			},
		],
	}
