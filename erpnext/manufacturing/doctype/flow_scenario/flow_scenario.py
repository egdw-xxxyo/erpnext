import frappe
from frappe import _
from frappe.model.document import Document


class FlowScenario(Document):
	def validate(self):
		if bool(self.route) == bool(self.warehouse_flow):
			frappe.throw(_("A scenario belongs to either a process route or a warehouse flow"))
