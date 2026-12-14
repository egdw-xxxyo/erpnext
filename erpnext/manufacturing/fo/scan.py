import frappe


def _reel(data):
	batch = frappe.db.get_value(
		"Batch", {"name": data, "qc_status": ("is", "set")}, ["name", "item"], as_dict=True
	)
	return batch and ("batch", {"doc": frappe.get_doc("Batch", batch.name), "item_code": batch.item})


def resolve(data):
	return _reel(data)
