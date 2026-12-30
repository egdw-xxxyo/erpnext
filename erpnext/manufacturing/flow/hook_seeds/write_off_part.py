from erpnext.manufacturing.flow import nonconforming

HOOK = {
	"label": "Списати непридатну деталь",
	"events": ["Button"],
	"description": "Списує деталь, яку працівник відсканував або вибрав, понад норму виробу. "
	"Потрібна кнопка, що питає деталь.",
}


def run(e):
	return nonconforming.write_off(e.unit, e.row, e.answers.part, e.answers.qty, e.employee, e.workplace)
