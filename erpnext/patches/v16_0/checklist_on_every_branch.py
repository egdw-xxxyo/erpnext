from hashlib import sha256

import frappe

from erpnext.manufacturing.flow import setup

HOOK = "check_checklist"
FORMER = "fb28f6ee868cdcb22be143a6ab70484621b92567e4e4e24c65cc00c8dbb9ebc6"


def execute():
	frappe.reload_doc("manufacturing", "doctype", "flow_hook")
	frappe.reload_doc("manufacturing", "doctype", "checklist_record")
	if not frappe.db.exists("Flow Hook", HOOK):
		return
	doc = frappe.get_doc("Flow Hook", HOOK)
	if sha256((doc.script or "").strip().encode()).hexdigest() != FORMER:
		return
	seed = setup.hook_seed(HOOK)
	doc.update({key: seed[key] for key in ("script", "tracks", "description")})
	doc.save(ignore_permissions=True)
