from frappe import _

from erpnext.manufacturing.flow import components, repairs

HOOK = {
	"label": "Списати в утиль при повторному обриві після перемотки",
	"events": ["Repair"],
	"description": "Спрацьовує, коли виріб іде в ремонт через обрив. Якщо матеріал на цьому етапі "
	"вже перемотували (виріб повертали на етап або матеріал перемотали з іншого виробу), "
	"виріб списується в утиль разом із компонентами. Звичайний ремонт без обриву не чіпає. "
	"Без цього хука кількість перемоток не обмежена.",
}


def run(e):
	if not e.broken or not components.was_rewound(e.unit, e.row.stage_no):
		return None
	remarks = _("Unit {0} scrapped: the material broke again after a rewind").format(e.unit.name)
	repairs.discard(e.unit, remarks)
	e.unit.update({"status": "Scrapped", "next_stage": 0, "repair_note": remarks})
	return remarks
