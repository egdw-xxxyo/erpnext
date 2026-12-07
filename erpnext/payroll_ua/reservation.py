"""Що рахується до зарплати для бронювання — одне правило для всіх перевірок.

Постанова № 76 вимагає «нараховану щомісячну заробітну плату» і не каже, з чого вона складається,
тож склад задають «Налаштування зарплатних податків»: відпускні входять (у місяць нарахування,
зокрема й перехідні), лікарняні — ні (Інструкція Держкомстату № 5). Це число використовують і
доплата в «Нарахуванні зарплати», і перевірка працівника та компанії в «Зміні окладу».
"""

import frappe
from frappe.utils import flt

from erpnext.hr import payroll_tax


def vacation_accrued(company, period_start) -> dict:
	"""Відпускні, нараховані кожному в місяці `period_start` «Відомістю відпускних»."""
	rows = frappe.db.sql(
		"""
		select item.employee, sum(item.gross) as gross
		from `tabVacation Pay Sheet Item` item
		join `tabVacation Pay Sheet` sheet on sheet.name = item.parent
		where sheet.company = %(company)s
			and sheet.period_start = %(start)s
			and sheet.docstatus < 2
			and item.paid = 1
		group by item.employee
		""",
		{"company": company, "start": period_start},
		as_dict=True,
	)

	return {row.employee: flt(row.gross, 2) for row in rows}


def counted(earned_official, sick_pay=0, vacation_pay=0) -> float:
	"""Нарахована офіційна сума мінус те, що за налаштуваннями не рахується, плюс відпускні.

	`earned_official` уже містить лікарняний, а відпускних не містить — вони йдуть окремо.
	"""
	counts_vacation, counts_sick = payroll_tax.reservation_counts()

	return flt(
		flt(earned_official)
		- (0 if counts_sick else flt(sick_pay))
		+ (flt(vacation_pay) if counts_vacation else 0),
		2,
	)
