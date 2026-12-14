from erpnext.manufacturing.flow import breaks

HOOK = {
	"label": "Повернути залишок матеріалу на партію",
	"events": ["Break"],
	"params": [
		{
			"fieldname": "whole",
			"label": "Whole Units Only",
			"fieldtype": "Check",
			"description": "Leave only whole units on the item (e.g. whole km), the rest goes back to the batch",
		}
	],
	"description": "При обриві лишає на виробі вказану кількість матеріалу, решту повертає на партію, "
	"з якої його взяли. Підказує кількість із приладів, що вміють її міряти (наприклад, OTDR).",
}


def run(e):
	return breaks.cut(e.unit, e.length, e.params.whole)


def measured(unit):
	return breaks.suggested(unit)
