import frappe


def _item_template(route):
	boms = frappe.get_all(
		"Process Route BOM", filters={"parent": route, "parenttype": "Process Route"}, pluck="bom"
	)
	items = [frappe.db.get_value("BOM", bom, "item") for bom in boms]
	templates = [
		frappe.db.get_value("Item", item, "quality_inspection_template")
		or frappe.db.get_value(
			"Item", frappe.db.get_value("Item", item, "variant_of"), "quality_inspection_template"
		)
		for item in items
		if item
	]
	found = list(dict.fromkeys(t for t in templates if t))
	return found[0] if len(found) == 1 else None


def execute():
	if not frappe.db.has_column("Process Route Stage", "inspection_template"):
		return
	rows = frappe.get_all(
		"Process Route Stage",
		filters={
			"parenttype": "Process Route",
			"inspection": "Device",
			"inspection_template": ("in", ["", None]),
		},
		fields=["name", "parent"],
	)
	[
		frappe.db.set_value(
			"Process Route Stage", row.name, "inspection_template", template, update_modified=False
		)
		for row in rows
		for template in [_item_template(row.parent)]
		if template
	]
	frappe.clear_cache(doctype="Process Route")
