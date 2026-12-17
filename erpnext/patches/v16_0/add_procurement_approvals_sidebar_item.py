import frappe

from erpnext.buying.procurement_final_approval import FINAL_APPROVER_ROLE
from erpnext.buying.procurement_workflow import DEPARTMENT_HEAD_ROLE


def execute():
	doctype = "Sidebar Menu Item"
	page = "procurement-approvals"
	globally = {"sidebar": ["is", "not set"]}
	if frappe.db.exists(doctype, {**globally, "link_to": page}):
		return
	if existing := frappe.db.exists(
		doctype, {**globally, "label": ["in", ["Погодження", "Procurement Approvals"]]}
	):
		frappe.db.set_value(doctype, existing, {"link_type": "Page", "link_to": page})
		return
	order = frappe.db.get_value(doctype, {"builtin": "Tasks"}, "sort_order") or 40
	frappe.get_doc(
		{
			"doctype": doctype,
			"label": "Procurement Approvals",
			"link_type": "Page",
			"link_to": page,
			"icon": "check",
			"sort_order": order + 1,
			"roles": [{"role": DEPARTMENT_HEAD_ROLE}, {"role": FINAL_APPROVER_ROLE}],
		}
	).insert(ignore_permissions=True)
