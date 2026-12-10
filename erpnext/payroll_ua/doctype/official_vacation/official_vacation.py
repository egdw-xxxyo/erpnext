"""Офіційна відпустка — запис табеля відпусток для кадрів.

Живе окремо від табеля обліку робочого часу: не створює відмітки відвідуваності й не впливає
на зарплату. З неї беруться баланс днів відпустки та відпускні (`Vacation Pay Sheet`).
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import date_diff, getdate


class OfficialVacation(Document):
	def validate(self):
		self.validate_period()
		self.validate_employment()
		self.validate_overlap()

	def validate_period(self):
		if getdate(self.from_date) > getdate(self.to_date):
			frappe.throw(_("The first day cannot be later than the last day."))

		self.days = date_diff(self.to_date, self.from_date) + 1

	def validate_employment(self):
		joined, relieved = frappe.db.get_value(
			"Employee", self.employee, ["date_of_joining", "relieving_date"]
		)

		if joined and getdate(self.from_date) < getdate(joined):
			frappe.throw(_("Vacation cannot start before the employee joined ({0}).").format(joined))

		if relieved and getdate(self.to_date) > getdate(relieved):
			frappe.throw(_("Vacation cannot end after the employee was relieved ({0}).").format(relieved))

	def validate_overlap(self):
		clash = frappe.db.get_value(
			"Official Vacation",
			{
				"employee": self.employee,
				"name": ("!=", self.name or ""),
				"from_date": ("<=", self.to_date),
				"to_date": (">=", self.from_date),
			},
			"name",
		)

		if clash:
			frappe.throw(_("The employee already has an official vacation in these dates: {0}").format(clash))
