import frappe

from erpnext.selling.doctype.production_request.production_request import DESCRIPTIONS, DOCTYPE


def execute():
	request = frappe.qb.DocType(DOCTYPE)
	has_notes = request[DESCRIPTIONS[0]].isnotnull() & (request[DESCRIPTIONS[0]] != "")
	for fieldname in DESCRIPTIONS[1:]:
		has_notes |= request[fieldname].isnotnull() & (request[fieldname] != "")

	rows = (
		frappe.qb.from_(request)
		.select(request.name, *(request[fieldname] for fieldname in DESCRIPTIONS))
		.where((request.description.isnull() | (request.description == "")) & has_notes)
		.run(as_dict=True)
	)
	for row in rows:
		description = "\n\n".join(row[fieldname].strip() for fieldname in DESCRIPTIONS if row[fieldname])
		frappe.db.set_value(DOCTYPE, row.name, "description", description, update_modified=False)
