import frappe
from frappe import _
from frappe.model.document import Document


class OperationChecklist(Document):
	def validate(self):
		if not self.steps and not self.instruction and not self.instruction_file:
			frappe.throw(_("Add an instruction, a file or at least one step"))
