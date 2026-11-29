"""Табель відпусток: офіційні відпустки, що ведуть кадри окремо від табеля обліку робочого часу.

Накопичено — 2 дні за повний місяць роботи (`vacation_rules.entitled_days`); використано —
дні, оплачені до ERP (`custom_vacation_paid_opening`), плюс записи «Офіційна відпустка».
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, get_last_day, getdate

from erpnext.payroll_ua import vacation_rules

DOCTYPE = "Official Vacation"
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


@frappe.whitelist()
def get_year(company, year, employee=None):
	_check("read")

	year = cint(year)
	employees = _employees(company, employee)
	vacations = _vacations(employees, getdate(f"{year}-12-31"))
	rows = []

	for person in employees:
		own = vacations.get(person.name, [])
		opening = flt(person.get(vacation_rules.OPENING_FIELD))
		months = []
		previous_accrued = vacation_rules.entitled_days(person.date_of_joining, add_days(f"{year}-01-01", -1))

		for month in range(1, 13):
			first = getdate(f"{year}-{month:02d}-01")
			last = get_last_day(first)
			accrued = vacation_rules.entitled_days(person.date_of_joining, last)
			spent = opening + _days_until(own, last)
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

		rows.append(_person(person) | {"months": months, "opening": opening})

	return {"year": year, "rows": rows}


@frappe.whitelist()
def get_month(company, year, month, employee=None):
	_check("read")

	first = getdate(f"{cint(year)}-{cint(month):02d}-01")
	last = get_last_day(first)
	employees = _employees(company, employee)
	vacations = _vacations(employees, last)
	rows = []

	for person in employees:
		own = vacations.get(person.name, [])
		opening = flt(person.get(vacation_rules.OPENING_FIELD))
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
		fields=["name", "employee_name", "department", "date_of_joining", vacation_rules.OPENING_FIELD],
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
