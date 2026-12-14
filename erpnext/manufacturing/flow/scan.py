import frappe


def _unit(data):
	return frappe.db.exists("Production Unit", data) and (
		"production_unit",
		{"doc": frappe.get_doc("Production Unit", data)},
	)


def _workstation(data):
	name = frappe.get_meta("Workstation").has_field("barcode") and frappe.db.get_value(
		"Workstation", {"barcode": data, "disabled": 0}, "name"
	)
	return name and ("workstation", {"doc": frappe.get_doc("Workstation", name)})


def _batch(data):
	item = frappe.db.get_value("Batch", data, "item")
	return item and ("batch", {"doc": frappe.get_doc("Batch", data), "item_code": item})


RESOLVERS = (_unit, _workstation, _batch)


def resolve(data):
	return next((part for part in (resolver(data) for resolver in RESOLVERS) if part), None)
