import frappe

ATTRIBUTE = "Прошивка"


def execute():
	"""The «Прошивка» serial attribute used to be hardcoded; it is now a row in each firmware's
	Attributes. Give every existing firmware the row it was implicitly using."""
	if not frappe.db.exists("Additional Attribute", ATTRIBUTE):
		frappe.get_doc(
			{
				"doctype": "Additional Attribute",
				"attribute_name": ATTRIBUTE,
				"description": "Версія прошивки, встановлена на конкретному екземплярі",
			}
		).insert(ignore_permissions=True)

	for name in frappe.get_all("Firmware", pluck="name"):
		doc = frappe.get_doc("Firmware", name)
		if doc.attributes:
			continue
		doc.append("attributes", {"attribute": ATTRIBUTE, "value": "{firmware} {version}"})
		doc.save(ignore_permissions=True)
