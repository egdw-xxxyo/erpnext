from erpnext.manufacturing.flow import checklist

HOOK = {
	"label": "Чек-лист закрито",
	"tracks": "Any",
	"events": ["Before Pass"],
	"description": "Не дає завершити етап, поки не відмічено всі обов'язкові пункти чек-листа. "
	"Працює на основній лінії та на гілках усіх типів. Етапи без чек-листа не чіпає.",
}


def run(e):
	return checklist.check(e)
