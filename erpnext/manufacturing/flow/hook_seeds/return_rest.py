from erpnext.manufacturing.flow import breaks

HOOK = {
	"label": "Повернути залишок матеріалу на партію",
	"events": ["Button"],
	"params": [
		{
			"fieldname": "whole",
			"label": "Whole Units Only",
			"fieldtype": "Check",
			"description": "Leave only whole units on the item (e.g. whole km), the rest goes back to the batch",
		}
	],
	"description": "Лишає на виробі вказану кількість матеріалу, решту повертає на партію, "
	"з якої його взяли. Потрібна кнопка, що питає кількість. "
	"Підказує кількість із приладів, що вміють її міряти (наприклад, OTDR).",
}


def run(e):
	return breaks.cut(e.unit, e.answers.qty, e.params.whole)


def preview(e):
	return breaks.cut(e.unit, e.answers.qty, e.params.whole)["reason"]


def measured(unit):
	return breaks.suggested(unit)
