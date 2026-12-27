from hashlib import sha256

import frappe

from erpnext.manufacturing.flow import setup

FORMER = {
	"print_label": "fa21a8f1b3225086018381a46acbe81b112873eaa50b494df376ba0f937bbca3",
	"print_blank_label": "7054146d6566f315c346e999a19563b9fd0fe43dab3278ef69a54615c38311df",
}


def _refresh(name, former):
	if not frappe.db.exists("Flow Hook", name):
		return
	doc = frappe.get_doc("Flow Hook", name)
	untouched = (
		doc.creation == doc.modified or sha256((doc.script or "").strip().encode()).hexdigest() == former
	)
	if not untouched:
		return
	doc.script = setup.hook_seed(name)["script"]
	doc.save(ignore_permissions=True)


def execute():
	frappe.reload_doc("manufacturing", "doctype", "printer_substitution")
	frappe.reload_doc("devices", "doctype", "print_job")
	frappe.reload_doc("manufacturing", "doctype", "flow_scenario_step")
	for name, former in FORMER.items():
		_refresh(name, former)
