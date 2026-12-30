import frappe


def _blank_rows():
	branches = frappe.get_all(
		"Process Route Branch",
		filters={"parenttype": "Process Route", "tracks": "Blank"},
		fields=["parent", "merge_operation"],
	)
	return [
		row.name
		for branch in branches
		for bom in frappe.get_all(
			"Process Route BOM", filters={"parent": branch.parent, "parenttype": "Process Route"}, pluck="bom"
		)
		for row in frappe.get_all(
			"BOM Item",
			filters={"parent": bom, "parenttype": "BOM", "operation": branch.merge_operation},
			fields=["name", "item_code", "stock_qty"],
		)
		for item in [
			frappe.db.get_value("Item", row.item_code, ["has_serial_no", "has_batch_no"], as_dict=True)
		]
		if item
		and not item.has_serial_no
		and not item.has_batch_no
		and row.stock_qty == frappe.db.get_value("BOM", bom, "quantity")
	]


def execute():
	if not frappe.db.has_column("BOM Item", "scan_at_stage"):
		return
	frappe.db.sql(
		"""update `tabBOM Item` bi join `tabItem` i on i.name = bi.item_code
		set bi.scan_at_stage = 1
		where bi.parenttype = 'BOM' and (i.has_serial_no = 1 or i.has_batch_no = 1)"""
	)
	if frappe.db.table_exists("Process Route Branch"):
		names = _blank_rows()
		names and frappe.db.sql("update `tabBOM Item` set flow_blank = 1 where name in %s", [tuple(names)])
