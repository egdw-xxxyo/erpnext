from erpnext.manufacturing.flow import labels

HOOK = {
	"label": "Етикетка бракованої заготовки",
	"events": ["Blank Rejected"],
	"tracks": "Blank",
	"params": [
		{
			"fieldname": "label_template",
			"label": "Label Template",
			"fieldtype": "Link",
			"options": "Label Template",
			"reqd": 1,
			"link_filters": {"reference_doctype": ["in", ["Stock Entry", "Item"]]},
		}
	],
	"description": "На етапі заготовки: коли оператор каже «Заготовка — брак», система списує заготовку, "
	"а цей хук друкує етикетку браку на принтері робочого місця. Заготовка не має номера, тому шаблон "
	"робиться для документа списання або для номенклатури.",
}


def run(e):
	return labels.print_rejected_blank(e.item_code, e.stock_entry, e.row.workplace, e.params.label_template)


def prints(e):
	return labels.planned(e.params.label_template)
