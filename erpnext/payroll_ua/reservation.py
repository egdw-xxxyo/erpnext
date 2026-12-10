"""Що рахується до зарплати для бронювання — одне правило для всіх перевірок.

Постанова № 76 вимагає «нараховану щомісячну заробітну плату». За роз'ясненням юриста до неї
входить усе, що виплачено офіційно за місяць: оклад, відпускні (у місяць нарахування, зокрема
й перехідні) та лікарняні. Це число використовують і
доплата в «Нарахуванні зарплати», і перевірка працівника та компанії в «Зміні окладу».
"""

import frappe
from frappe.utils import flt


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


def counted(earned_official, sick_fund=0, vacation_pay=0) -> float:
	"""Усе офіційно нараховане за місяць: оклад за дні, лікарняні й відпускні.

	Юрист підтвердив: до мінімуму бронювання рахується все виплачене офіційно. `earned_official`
	уже містить частину роботодавця лікарняного, а відпускних і частини фонду не містить —
	вони йдуть окремо.
	"""
	return flt(flt(earned_official) + flt(sick_fund) + flt(vacation_pay), 2)
