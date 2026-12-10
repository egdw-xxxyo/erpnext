"""Вхідний залишок відпусток: скільки днів за певний робочий рік працівник уже взяв і отримав
відпускні до ERP. Робочий рік починається в річницю прийому на роботу."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from erpnext.payroll_ua import vacation_rules, vacation_schedule


class VacationOpening(Document):
	def validate(self):
		vacation_schedule.check_initial_edit()

		if flt(self.days) < 0:
			frappe.throw(_("The days already paid cannot be negative."))

		if flt(self.days) > vacation_rules.ANNUAL_DAYS:
			frappe.msgprint(
				_("{0} days is more than the annual {1} days for one work year.").format(
					flt(self.days), vacation_rules.ANNUAL_DAYS
				),
				indicator="orange",
				alert=True,
			)

		clash = frappe.db.get_value(
			"Vacation Opening",
			{"employee": self.employee, "work_year": self.work_year, "name": ("!=", self.name or "")},
		)

		if clash:
			frappe.throw(
				_("The employee already has an opening balance for this work year: {0}").format(clash)
			)

	def on_trash(self):
		vacation_schedule.check_initial_edit()
