"""Виплати лікарняних: кожен проведений випадок, частину роботодавця якого ще не виплачено.

Платиться протягом місяця зі сторінки, як і відпускні, а не разом із зарплатою: місячна
відомість потім лише зараховує виплачене до місяця (див. `sick_rules.employer_pay`).
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from erpnext.payroll_ua import sick_rules


@frappe.whitelist()
def get_data(company):
	frappe.has_permission("Sick Leave Case", "read", throw=True)

	cases = frappe.get_all(
		"Sick Leave Case",
		filters={
			"company": company,
			"docstatus": 1,
			"status": ("!=", "Cancelled"),
			"employer_days": (">", 0),
			"employer_paid_date": ("is", "not set"),
		},
		fields=[
			"name",
			"employee",
			"employee_name",
			"case_type",
			"start_date",
			"end_date",
			"employer_days",
			"employer_gross",
		],
		order_by="start_date asc",
	)
	departments = {
		row.name: row.department
		for row in frappe.get_all(
			"Employee",
			filters={"name": ("in", [case.employee for case in cases])},
			fields=["name", "department"],
		)
	}
	rows = []

	for case in cases:
		if not flt(case.employer_gross):
			continue

		taxes = sick_rules.taxes(flt(case.employer_gross), case.employee, case.case_type)
		rows.append(
			{
				"case": case.name,
				"employee": case.employee,
				"employee_name": case.employee_name,
				"department": departments.get(case.employee),
				"first_day": case.start_date,
				"last_day": case.end_date,
				"days": case.employer_days,
				"gross": taxes.gross,
				"net": taxes.net,
			}
		)

	rows.sort(key=lambda row: (row["first_day"], row["employee_name"] or ""))

	return {"rows": rows, "today": getdate(nowdate())}


@frappe.whitelist()
def pay(case, posting_date=None):
	"""Виплачує частину роботодавця вказаного випадку."""
	frappe.has_permission("Sick Leave Case", "write", throw=True)

	doc = frappe.get_doc("Sick Leave Case", case)
	entries = doc.pay_employer(posting_date or nowdate())

	return {"case": doc.name, "entries": entries}
