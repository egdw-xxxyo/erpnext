"""Reviewed source of truth for the `Приймання FO` and `ОТК FO` Workplace Scripts."""

RECEIVING_SCRIPT = "Приймання FO"
INSPECTION_SCRIPT = "ОТК FO"
RECEIPT_CONFIRM = "Провести накладну[ {receipt}]?[ Бобін у ній: {counted}.]"
DROP_CONFIRM = "Прибрати бобіну {last_reel} з прихідної[ {receipt}]? Партію буде видалено"
ENTRY_CONFIRM = "Оприбуткувати шматки[ {receipt_entry}]?[ Усього: {counted}.]"


MEASURED_MAIN = """

def on_measurement(e):
    from erpnext.manufacturing.fo.reel_scanner import on_measurement as reel_measurement

    return reel_measurement(e)
"""


def _main(script_name, measured=False):
	return f"""
from erpnext.devices.doctype.workplace_script.workplace_script import run_state


def on_scan(e):
    return run_state("{script_name}", e, scripts=scripts)
""" + (MEASURED_MAIN if measured else "")


def _state_body(state):
	return f"""
from erpnext.manufacturing.fo.reel_scanner import on_scan as reel_scan


def on_scan(e):
    return reel_scan(e, "{state}")
"""


def _transition(src, event, dst, button_label=None, confirm=None):
	return {
		"from_state": src,
		"event": event,
		"to_state": dst,
		"button_label": button_label,
		"confirm": confirm,
	}


def _definition(name, states, transitions, context_fields, measured=False):
	return {
		"doctype": "Workplace Script",
		"script_name": name,
		"is_active": 0,
		"otdr_session": int(name == RECEIVING_SCRIPT),
		"script": _main(name, measured),
		"states": [{**row, "on_enter_script": _state_body(row["state"])} for row in states],
		"transitions": [_transition(*row) for row in transitions],
		"context_fields": context_fields,
	}


def receiving():
	return _definition(
		RECEIVING_SCRIPT,
		[
			{"state": "receiving", "label": "Приймання бобін", "is_initial": 1},
			{"state": "reel_open", "label": "Бобіна на посту"},
		],
		[
			("receiving", "бобіна", "reel_open"),
			("receiving", "CMD-FO-NO-BARCODE", "reel_open", "Нова бобіна без штрихкоду"),
			("receiving", "CMD-FO-SUBMIT", "receiving", "Провести накладну", RECEIPT_CONFIRM),
			("receiving", "CMD-FO-DROP-REEL", "receiving", "Скасувати збережену бобіну", DROP_CONFIRM),
			("reel_open", "бобіна", "reel_open"),
			("reel_open", "CMD-FO-APPLY-OTDR", "reel_open"),
			("reel_open", "CMD-FO-DONE", "receiving", "Зберегти бобіну"),
			("reel_open", "CMD-FO-CANCEL", "receiving", "Скасувати бобіну"),
		],
		[
			{
				"key": "purchase_order",
				"label": "Замовлення постачальнику",
				"fieldtype": "Link",
				"link_doctype": "Purchase Order",
				"link_filters": '{"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]], "supplier": "{supplier?}", "_with_items": {"has_batch_no": 1, "has_variants": 0, "item_name": ["like", "%Волокно%"]}}',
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
				"link_filters": '{"has_batch_no": 1, "has_variants": 0, "disabled": 0, "item_name": ["like", "%Волокно%"], "_in_purchase_order": "{purchase_order}"}',
				"show_in_app": 1,
				"app_editable": 1,
				"is_primary": 1,
				"keep_on_timeout": 1,
				"is_required": 1,
			},
			{
				"key": "reel",
				"label": "Бобіна",
				"fieldtype": "Link",
				"link_doctype": "Batch",
				"show_in_app": 1,
			},
			{
				"key": "otdr_pending",
				"label": "Замір OTDR, не підставлено",
				"fieldtype": "Data",
				"show_in_app": 1,
				"description": "Новий замір рефлектометра — «Підставити замір»",
			},
			{
				"key": "km",
				"label": "Довжина бобіни за заміром, км",
				"fieldtype": "Float",
				"description": "«Підставити замір» або вручну, потім «Зберегти бобіну»",
				"show_in_app": 1,
				"app_editable": 1,
			},
			{
				"key": "nominal_km",
				"label": "Довжина від виробника, км",
				"fieldtype": "Float",
				"description": "З етикетки виробника, лишається для наступних бобін. Обов'язкова із замовленням: за нею прихідна сходиться із замовленням і рахунком, замір зберігається окремо",
				"show_in_app": 1,
				"app_editable": 1,
				"keep_on_timeout": 1,
			},
			{
				"key": "no_measure",
				"label": "Без заміру",
				"fieldtype": "Check",
				"description": "Скан штрихкоду одразу зберігає бобіну за довжиною від виробника, без «Зберегти бобіну». Фактичну довжину не вводять, бобіна позначається «Потребує заміру»",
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
				"key": "last_reel",
				"label": "Остання збережена бобіна",
				"fieldtype": "Link",
				"link_doctype": "Batch",
				"description": "Її прибирає «Скасувати збережену бобіну», поки прихідна не проведена",
				"show_in_app": 1,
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
		measured=True,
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
		"otdr_session": 1,
		"script": INVENTORY_MAIN,
		"states": [
			{"state": "inventory", "label": "Інвентаризація волокна", "is_initial": 1},
			{"state": "piece_open", "label": "Шматок на посту"},
		],
		"transitions": [
			_transition(*row)
			for row in (
				("inventory", "бобіна", "piece_open"),
				("inventory", "CMD-FO-NO-BARCODE", "piece_open", "Новий шматок без штрихкоду"),
				("inventory", "CMD-FO-SUBMIT", "inventory", "Оприбуткувати все", ENTRY_CONFIRM),
				("piece_open", "бобіна", "piece_open"),
				("piece_open", "CMD-FO-APPLY-OTDR", "piece_open"),
				("piece_open", "CMD-FO-DONE", "inventory", "Зберегти шматок"),
				("piece_open", "CMD-FO-CANCEL", "inventory", "Скасувати шматок"),
			)
		],
		"context_fields": [
			_setting(
				"item_code",
				"Волокно",
				"Link",
				link_doctype="Item",
				link_filters='{"has_batch_no": 1, "has_variants": 0, "disabled": 0, "item_name": ["like", "%Волокно%"]}',
				is_required=1,
			),
			_setting(
				"warehouse",
				"Склад волокна",
				"Link",
				link_doctype="Warehouse",
				link_filters='{"is_group": 0}',
				description="Потрібен лише для шматків «Не в утиль»",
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
				"description": "«Підставити замір» або вручну, потім «Зберегти шматок»",
			},
			{
				"key": "otdr_pending",
				"label": "Замір OTDR, не підставлено",
				"fieldtype": "Data",
				"show_in_app": 1,
				"description": "Новий замір рефлектометра — «Підставити замір»",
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
