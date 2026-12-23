from erpnext.manufacturing.flow import checklist

HOOK = {
	"label": "Чек-лист закрито",
	"events": ["Before Pass"],
	"description": "Не пускає виріб далі, поки на етапі не відмічено всі обов'язкові пункти чек-листа "
	"операції цього виробу. Етапи без чек-листа не чіпає.",
}


def run(e):
	return checklist.check_closed(e.unit, e.row)
