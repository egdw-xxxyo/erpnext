"""Вхідний залишок відпусток: скільки днів за певний робочий рік працівник уже взяв і отримав
відпускні до ERP. Робочий рік починається в річницю прийому на роботу."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class VacationOpening(Document):
	def validate(self):
		if flt(self.days) < 0:
			frappe.throw(_("The days already paid cannot be negative."))

		clash = frappe.db.get_value(
			"Vacation Opening",
			{"employee": self.employee, "work_year": self.work_year, "name": ("!=", self.name or "")},
		)

		if clash:
			frappe.throw(
				_("The employee already has an opening balance for this work year: {0}").format(clash)
			)
