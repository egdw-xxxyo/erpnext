import frappe
from frappe import _
from frappe.model.document import Document


class FlowButton(Document):
	def validate(self):
		self.command = self.command or f"CMD-BTN-{frappe.generate_hash(length=8).upper()}"

	def on_update(self):
		if not frappe.db.exists("Scanner Command", {"barcode_id": self.command}):
			taken = frappe.db.exists("Scanner Command", self.button_name)
			frappe.get_doc(
				{
					"doctype": "Scanner Command",
					"name": f"{self.button_name} ({self.command})" if taken else self.button_name,
					"barcode_id": self.command,
					"description": self.description,
				}
			).insert(ignore_permissions=True)

	def on_trash(self):
		used = frappe.get_all(
			"Process Route Button", filters={"button": self.name}, pluck="parent", distinct=True
		)
		if used:
			frappe.throw(_("Button {0} is used by routes: {1}").format(self.name, ", ".join(used)))
		command = frappe.db.get_value("Scanner Command", {"barcode_id": self.command}, "name")
		if command:
			frappe.delete_doc("Scanner Command", command, ignore_permissions=True)
