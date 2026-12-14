import frappe

from erpnext.manufacturing.fo.reels import THICKNESS_ATTRIBUTE


def _variant_thickness():
	return dict(
		frappe.db.sql(
			"""
			select parent, attribute_value
			from `tabItem Variant Attribute`
			where parenttype = 'Item' and attribute = %s and ifnull(attribute_value, '') != ''
			""",
			THICKNESS_ATTRIBUTE,
		)
	)


def _rows(batches):
	return {
		row.parent: row
		for row in frappe.get_all(
			"Batch Attribute",
			filters={
				"parenttype": "Batch",
				"parent": ("in", batches or [""]),
				"attribute": THICKNESS_ATTRIBUTE,
			},
			fields=["name", "parent", "attribute_value"],
		)
	}


def _next_idx(batch_no):
	return (
		frappe.db.sql(
			"select ifnull(max(idx), 0) from `tabBatch Attribute` where parenttype = 'Batch' and parent = %s",
			batch_no,
		)[0][0]
		+ 1
	)


def _apply(batch_no, value, row):
	if row:
		if row.attribute_value != value:
			frappe.db.set_value("Batch Attribute", row.name, "attribute_value", value, update_modified=False)
		return
	frappe.get_doc(
		{
			"doctype": "Batch Attribute",
			"parent": batch_no,
			"parenttype": "Batch",
			"parentfield": "batch_attributes",
			"idx": _next_idx(batch_no),
			"attribute": THICKNESS_ATTRIBUTE,
			"attribute_value": value,
		}
	).db_insert()


def execute():
	thickness = _variant_thickness()
	batches = frappe.get_all(
		"Batch",
		filters={"item": ("in", list(thickness) or [""]), "qc_status": ("is", "set")},
		fields=["name", "item"],
	)
	rows = _rows([batch.name for batch in batches])
	[_apply(batch.name, thickness[batch.item], rows.get(batch.name)) for batch in batches]
