from erpnext.manufacturing.flow import labels

HOOK = {
	"label": "Надрукувати етикетку",
	"events": ["Start", "After Pass", "Measured", "Repair"],
	"params": [
		{
			"fieldname": "label_template",
			"label": "Label Template",
			"fieldtype": "Link",
			"options": "Label Template",
			"link_filters": {"reference_doctype": ["in", ["Production Unit", "Serial No"]]},
			"description": "Empty: the serial number label of the item",
		}
	],
	"description": "Друкує етикетку на принтері робочого місця. Без шаблону в маршруті друкує "
	"етикетку серійного номера виробу (якщо він уже є), з шаблоном — етикетку за цим шаблоном.",
}


def run(e):
	if not e.params.label_template:
		return e.unit.serial_no and labels.print_serial_label(e.unit.serial_no, e.row.workplace)
	return labels.print_stage_label(e.unit, e.row, e.params.label_template)


def prints(e):
	return labels.planned(e.params.label_template, e.item_code, e.workplace)
