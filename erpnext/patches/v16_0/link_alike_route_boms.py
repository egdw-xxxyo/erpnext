import frappe


def _family(bom):
	item, company = frappe.db.get_value("BOM", bom, ["item", "company"])
	return frappe.db.get_value("Item", item, "variant_of") or item, company


def _operations(bom):
	return frozenset(
		frappe.get_all("BOM Operation", filters={"parent": bom, "parenttype": "BOM"}, pluck="operation")
	)


def _kind(bom):
	return (_family(bom), _operations(bom))


def _routes_like(bom, links):
	kind = _kind(bom)
	return list(dict.fromkeys(row.parent for row in links if kind[1] and _kind(row.bom) == kind))


def _append(route, bom):
	doc = frappe.get_doc("Process Route", route)
	item_code, item_name = frappe.db.get_value("BOM", bom, ["item", "item_name"])
	row = doc.append("boms", {"bom": bom, "item_code": item_code, "item_name": item_name})
	row.db_insert()


def execute():
	if not frappe.db.table_exists("Process Route BOM"):
		return
	active = frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
	links = frappe.get_all(
		"Process Route BOM",
		filters={"parenttype": "Process Route", "parent": ("in", active or [""])},
		fields=["parent", "bom"],
	)
	linked = {row.bom for row in links}
	found = [
		(routes[0], bom)
		for bom in frappe.get_all("BOM", filters={"docstatus": 1}, pluck="name")
		if bom not in linked
		for routes in [_routes_like(bom, links)]
		if len(routes) == 1
	]
	[_append(route, bom) for route, bom in found]
	frappe.clear_cache(doctype="Process Route")
