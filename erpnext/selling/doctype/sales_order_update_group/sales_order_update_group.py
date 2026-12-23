from frappe.model.document import Document

from erpnext.selling.doctype.sales_order.order_setup import validate_recipients


class SalesOrderUpdateGroup(Document):
	def validate(self):
		self.group_name = (self.group_name or "").strip()
		validate_recipients(self, "members")
