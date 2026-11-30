"""Табель відпусток: офіційні відпустки, що ведуть кадри окремо від табеля обліку робочого часу.

Накопичено — 2 дні за повний місяць роботи (`vacation_rules.entitled_days`); використано —
дні, оплачені до ERP (`custom_vacation_paid_opening`), плюс записи «Офіційна відпустка».
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, date_diff, flt, get_last_day, getdate, nowdate

from erpnext.hr import average_pay, payroll_tax
from erpnext.hr.salary_advance import _holiday_dates, _holiday_list
from erpnext.payroll_ua import vacation_rules

DOCTYPE = "Official Vacation"
OPENING = "Vacation Opening"
# Закон «Про відпустки», ст. 12: невикористана частина — не пізніше 12 місяців після робочого року.
GRACE_MONTHS = 12
ROLES = ("HR Manager", "HR User", "System Manager")


def official_days(employees: list, start, end) -> dict:
	"""Календарні дні офіційних відпусток: `{працівник: [дати]}` у межах `start`–`end`."""
	if not employees:
		return {}

	start, end = getdate(start), getdate(end)
	result = {}

	for row in frappe.get_all(
		DOCTYPE,
		filters={"employee": ("in", employees), "from_date": ("<=", end), "to_date": (">=", start)},
		fields=["employee", "from_date", "to_date"],
	):
		day = max(getdate(row.from_date), start)
		last = min(getdate(row.to_date), end)
		days = result.setdefault(row.employee, [])

		while day <= last:
			days.append(day)
			day = add_days(day, 1)

	return {employee: sorted(set(days)) for employee, days in result.items()}


def initial_edit_allowed() -> bool:
	"""Чи можна вносити початково використані дні (потрібно раз під час міграції)."""
	value = payroll_tax._setting("allow_initial_vacation_edit")

	return True if value is None else bool(cint(value))


def check_initial_edit():
	if not initial_edit_allowed():
		frappe.throw(
			_("Editing the initial vacation days is turned off in Payroll Tax Settings."),
			frappe.PermissionError,
		)


def opening_days(employees: list) -> dict:
	"""Скільки днів кожному вже оплачено до ERP: суми за робочі роки плюс загальна цифра з картки."""
	if not employees:
		return {}

	result = {
		row.name: flt(row.get(vacation_rules.OPENING_FIELD))
		for row in frappe.get_all(
			"Employee", filters={"name": ("in", employees)}, fields=["name", vacation_rules.OPENING_FIELD]
		)
	}

	for row in frappe.get_all(OPENING, filters={"employee": ("in", employees)}, fields=["employee", "days"]):
		result[row.employee] = result.get(row.employee, 0) + flt(row.days)

	return result


@frappe.whitelist()
def get_year(company, year, employee=None):
	_check("read")

	year = cint(year)
	employees = _employees(company, employee)
	year_end = getdate(f"{year}-12-31")
	vacations = _vacations(employees, year_end)
	openings = opening_days([person.name for person in employees])
	by_year = _opening_by_year(employees)
	unofficial = _attendance_vacation_days(company, employees, getdate(f"{year}-01-01"), year_end)
	rows = []

	for person in employees:
		own = vacations.get(person.name, [])
		opening = openings.get(person.name, 0)
		official_taken = _days_between(own, getdate(f"{year}-01-01"), year_end)
		explicit = by_year.get(person.name, {})
		legacy = flt(person.get(vacation_rules.OPENING_FIELD))
		months = []
		previous_accrued = vacation_rules.entitled_days(person.date_of_joining, add_days(f"{year}-01-01", -1))

		for month in range(1, 13):
			first = getdate(f"{year}-{month:02d}-01")
			last = get_last_day(first)
			accrued = vacation_rules.entitled_days(person.date_of_joining, last)
			spent = legacy + _initial_until(person, explicit, last) + _days_until(own, last)
			months.append(
				{
					"month": month,
					"taken": _days_between(own, first, last),
					"earned": accrued - previous_accrued,
					"accrued": accrued,
					"spent": spent,
					"balance": accrued - spent,
				}
			)
			previous_accrued = accrued

		years = _work_years(person, explicit, legacy, _days_until(own, year_end), year_end)
		rows.append(
			_person(person)
			| {
				"months": months,
				"opening": opening,
				"work_years": years,
				"overdue": sum(year_row["overdue"] for year_row in years),
				"legacy_opening": legacy,
				"as_of": year_end,
				"official_taken": official_taken,
				"unofficial_taken": unofficial.get(person.name, 0),
				"difference": unofficial.get(person.name, 0) - official_taken,
			}
		)

	return {"year": year, "rows": rows, "can_edit_initial": initial_edit_allowed()}


@frappe.whitelist()
def get_month(company, year, month, employee=None):
	_check("read")

	first = getdate(f"{cint(year)}-{cint(month):02d}-01")
	last = get_last_day(first)
	employees = _employees(company, employee)
	vacations = _vacations(employees, last)
	openings = opening_days([person.name for person in employees])
	rows = []

	for person in employees:
		own = vacations.get(person.name, [])
		opening = openings.get(person.name, 0)
		accrued = vacation_rules.entitled_days(person.date_of_joining, last)
		spent = opening + _days_until(own, last)
		rows.append(
			_person(person)
			| {
				"accrued": accrued,
				"spent": spent,
				"balance": accrued - spent,
				"vacations": [
					{
						"name": row.name,
						"from_date": row.from_date,
						"to_date": row.to_date,
						"days": row.days,
						"note": row.note,
						"status": row.status,
					}
					for row in own
					if getdate(row.from_date) <= last and getdate(row.to_date) >= first
				],
			}
		)

	return {"first": first, "last": last, "rows": rows}


@frappe.whitelist()
def save_vacation(employee, from_date, to_date, note=None, name=None):
	if name:
		_check("write")
		doc = frappe.get_doc(DOCTYPE, name)
		doc.update({"from_date": from_date, "to_date": to_date, "note": note})
		doc.save()
	else:
		_check("create")
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"employee": employee,
				"from_date": from_date,
				"to_date": to_date,
				"note": note,
			}
		).insert()

	return doc.name


@frappe.whitelist()
def save_opening(employee, days, work_year=None):
	"""Вхідний залишок: за робочий рік (`work_year`) або загальна цифра без року (картка працівника)."""
	_check("write")
	check_initial_edit()

	days = flt(days)

	if days < 0:
		frappe.throw(_("The days already paid cannot be negative."))

	if work_year in (None, "", "null"):
		frappe.db.set_value("Employee", employee, vacation_rules.OPENING_FIELD, days)
		return

	name = frappe.db.get_value(OPENING, {"employee": employee, "work_year": cint(work_year)})

	if name and not days:
		frappe.delete_doc(OPENING, name)
	elif name:
		frappe.db.set_value(OPENING, name, "days", days)
	elif days:
		frappe.get_doc(
			{"doctype": OPENING, "employee": employee, "work_year": cint(work_year), "days": days}
		).insert()


@frappe.whitelist()
def delete_vacation(name):
	_check("delete")
	frappe.delete_doc(DOCTYPE, name)


def _check(ptype):
	frappe.has_permission(DOCTYPE, ptype, throw=True)

	if not set(frappe.get_roles()) & set(ROLES):
		frappe.throw(_("Only HR can work with the vacation schedule."), frappe.PermissionError)


def _employees(company, employee=None) -> list:
	filters = {"company": company}

	if employee:
		filters["name"] = employee
	else:
		filters["status"] = "Active"

	return frappe.get_all(
		"Employee",
		filters=filters,
		fields=[
			"name",
			"employee_name",
			"department",
			"holiday_list",
			"date_of_joining",
			vacation_rules.OPENING_FIELD,
		],
		order_by="department asc, employee_name asc",
	)


def _vacations(employees, until) -> dict:
	names = [person.name for person in employees]

	if not names:
		return {}

	result = {}

	for row in frappe.get_all(
		DOCTYPE,
		filters={"employee": ("in", names), "from_date": ("<=", until)},
		fields=["name", "employee", "from_date", "to_date", "days", "note", "status"],
		order_by="from_date asc",
	):
		row.from_date, row.to_date = getdate(row.from_date), getdate(row.to_date)
		result.setdefault(row.employee, []).append(row)

	return result


def _days_between(vacations, first, last) -> int:
	total = 0

	for row in vacations:
		start, end = max(row.from_date, first), min(row.to_date, last)

		if start <= end:
			total += date_diff(end, start) + 1

	return total


def _days_until(vacations, last) -> int:
	return _days_between(vacations, getdate("1900-01-01"), last)


def _person(person) -> dict:
	return {
		"employee": person.name,
		"employee_name": person.employee_name,
		"department": person.department,
		"date_of_joining": person.date_of_joining,
	}


def _opening_by_year(employees) -> dict:
	names = [person.name for person in employees]
	result = {}

	if not names:
		return result

	for row in frappe.get_all(
		OPENING, filters={"employee": ("in", names)}, fields=["employee", "work_year", "days"]
	):
		result.setdefault(row.employee, {})[cint(row.work_year)] = flt(row.days)

	return result


def _full_months(start, until) -> int:
	months = 0

	while months < 12 and getdate(add_months(start, months + 1)) <= add_days(until, 1):
		months += 1

	return months


def _work_years(person, opening_by_year, legacy, vacation_days, as_of, today=None) -> list:
	"""Робочі роки працівника: нараховано, використано, залишок і строк, до якого дні треба дати.

	Дні відпусток і загальний вхідний залишок списуються найстаршим роком першими (FIFO), після
	вхідного залишку, заданого для конкретного року. Нараховане й використане — станом на `as_of`,
	а прострочення — відносно сьогодні.
	"""
	if not person.date_of_joining:
		return []

	as_of = getdate(as_of)
	today = getdate(today or nowdate())
	joined = getdate(person.date_of_joining)
	opening_by_year = {
		year: days for year, days in opening_by_year.items() if _work_year_start(joined, year) <= as_of
	}
	last_index = max(as_of.year - joined.year, max(opening_by_year, default=0) - joined.year, 0)

	if getdate(add_months(joined, 12 * last_index)) > as_of:
		last_index = max(last_index - 1, 0)

	years = []
	pool = flt(legacy) + flt(vacation_days)

	for index in range(last_index + 1):
		start = getdate(add_months(joined, 12 * index))
		end = add_days(getdate(add_months(joined, 12 * (index + 1))), -1)
		explicit = flt(opening_by_year.get(start.year, 0))
		room = max(vacation_rules.ANNUAL_DAYS - explicit, 0)
		last = index == last_index
		taken = pool if last else min(pool, room)
		pool -= taken
		accrued = (
			_full_months(start, min(end, as_of)) * vacation_rules.ACCRUAL_PER_MONTH if start <= as_of else 0
		)
		used = explicit + taken
		deadline = getdate(add_months(end, GRACE_MONTHS))
		balance = accrued - used
		years.append(
			{
				"work_year": start.year,
				"from_date": start,
				"to_date": end,
				"accrued": accrued,
				"explicit": explicit,
				"used": used,
				"balance": balance,
				"limit": vacation_rules.ANNUAL_DAYS,
				"deadline": deadline,
				"overdue": max(balance, 0) if deadline < today else 0,
			}
		)

	return years


def _work_year_start(joined, year):
	"""Початок робочого року, що починається в календарному `year` (річниця прийому)."""
	joined = getdate(joined)

	return max(getdate(add_months(joined, 12 * (cint(year) - joined.year))), joined)


def _initial_until(person, opening_by_year, last) -> float:
	"""Початково використані дні за робочі роки, що вже почалися до `last`."""
	if not person.date_of_joining:
		return 0

	return sum(
		flt(days)
		for year, days in opening_by_year.items()
		if _work_year_start(person.date_of_joining, year) <= getdate(last)
	)


def _attendance_vacation_days(company, employees, start, end) -> dict:
	"""Календарні дні відпустки за табелем відвідуваності (неофіційні) за період: `{працівник: дні}`."""
	names = [person.name for person in employees]
	cache = {}
	holiday_lists = {person.name: _holiday_list(person, company) for person in employees}
	absences = average_pay.absence_calendar(
		names,
		start,
		end,
		lambda name: _holiday_dates(holiday_lists.get(name), start, end, cache),
	)

	return {
		name: len((kinds or {}).get(average_pay.VACATION) or {}) for name, kinds in absences.items()
	}
