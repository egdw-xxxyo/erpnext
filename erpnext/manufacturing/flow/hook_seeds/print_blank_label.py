from erpnext.manufacturing.flow import labels

HOOK = {
	"label": "Етикетка заготовки",
	"events": ["After Pass"],
	"tracks": "Blank",
	"params": [
		{
			"fieldname": "label_template",
			"label": "Label Template",
			"fieldtype": "Link",
			"options": "Label Template",
			"reqd": 1,
			"link_filters": {"reference_doctype": ["=", "Production Unit"]},
		}
	],
	"description": "На етапі заготовки (гілка, що маркує заготовки): коли оператор каже «Заготовка годна», "
	"система заводить виріб і цей хук друкує його етикетку на принтері робочого місця. "
	"Етикетки заздалегідь не друкуються.",
}


def run(e):
	return labels.print_stage_label(e.unit, e.row, e.params.label_template)


def prints(e):
	return labels.planned(e.params.label_template)
