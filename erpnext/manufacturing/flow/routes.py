import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.caching import request_cache


def _active_links():
	active = frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
	return frappe.get_all(
		"Process Route BOM",
		filters={"parenttype": "Process Route", "parent": ("in", active or [""])},
		fields=["parent", "bom"],
		order_by="parent asc, idx asc",
	)


def _routes_of(bom, links):
	return list(dict.fromkeys(row.parent for row in links if row.bom == bom))


def find_route(bom):
	found = _routes_of(bom, _active_links()) if bom else []
	return found[0] if len(found) == 1 else None


def active_route(bom):
	found = _routes_of(bom, _active_links())
	if not found:
		frappe.throw(_("BOM {0} is on no active process route: add it to a route").format(bom))
	if len(found) > 1:
		frappe.throw(
			_("BOM {0} is on several active routes: {1}. Keep it on one").format(bom, ", ".join(found))
		)
	return found[0]


def route_boms(route, **filters):
	linked = [row.bom for row in route_doc(route).boms if row.bom]
	return frappe.get_all(
		"BOM", filters={"name": ("in", linked or [""]), "docstatus": 1, **filters}, pluck="name"
	)


def route_doc(route):
	return frappe.get_cached_doc("Process Route", route)


@request_cache
def bom_operations(bom):
	return frozenset(
		frappe.get_all("BOM Operation", filters={"parent": bom, "parenttype": "BOM"}, pluck="operation")
	)


@request_cache
def bom_pieces(bom):
	return {
		row.operation: max(cint(row.pieces_per_item), 1)
		for row in frappe.get_all(
			"BOM Operation",
			filters={"parent": bom, "parenttype": "BOM"},
			fields=["operation", "pieces_per_item"],
		)
	}


def pieces(bom, operation):
	return bom_pieces(bom).get(operation, 1)


@frappe.whitelist()
def parts_per_item(boms: str | list):
	frappe.has_permission("Process Route", "read", throw=True)
	return {bom: bom_pieces(bom) for bom in frappe.parse_json(boms)}


def unit_bom(unit):
	return frappe.db.get_value("Work Order", unit.work_order, "bom_no")


def path(route, branch, bom):
	operations = bom_operations(bom)
	return [
		row
		for row in route_doc(route).stages
		if (row.branch or "") == (branch or "") and (not operations or row.operation in operations)
	]


def unit_path(unit):
	return path(unit.route, unit.branch, unit_bom(unit))


def following(unit, stage_no):
	return next((row for row in unit_path(unit) if row.idx > stage_no), None)


def unit_branches(route):
	return [row for row in route_doc(route).branches if row.tracks == "Unit"]


def counted_branches(route):
	return [row for row in route_doc(route).branches if row.tracks == "Quantity"]


def counted_branch(route, stage):
	return next((row for row in counted_branches(route) if row.branch_name == stage.branch), None)


def counted_joining(route, operation, bom):
	return [
		row
		for row in counted_branches(route)
		if row.merge_operation == operation and path(route, row.branch_name, bom)
	]


def carried(route, stage, bom):
	return [
		found
		for row in counted_joining(route, stage.operation, bom)
		for own in path(route, row.branch_name, bom)
		for found in [*carried(route, own, bom), own]
	]


def lands_at(route, stage):
	branch = counted_branch(route, stage)
	if not branch:
		return stage
	target = next(row for row in route_doc(route).stages if row.operation == branch.merge_operation)
	return lands_at(route, target)


def joining(route, operation, bom):
	return [
		row
		for row in unit_branches(route)
		if row.merge_operation == operation and path(route, row.branch_name, bom)
	]


def upstream(route, branch):
	operations = {row.operation for row in route_doc(route).stages if (row.branch or "") == branch}
	return [
		branch,
		*(
			name
			for row in [*unit_branches(route), *counted_branches(route)]
			if row.merge_operation in operations
			for name in upstream(route, row.branch_name)
		),
	]


def starts(route, bom):
	return [
		stages[0]
		for branch in ["", *(row.branch_name for row in unit_branches(route))]
		for stages in [path(route, branch, bom)]
		if stages
	]


def entry(route, workplace, bom, unit_name):
	starts_ = starts(route, bom)
	served = [row for row in starts_ if _serves(workplace, row.operation)]
	if len(served) == 1:
		return served[0]
	if served:
		frappe.throw(
			_("Workplace {0} starts several branches of route {1}: {2}").format(
				workplace, route, ", ".join(row.stage_name for row in served)
			)
		)
	frappe.throw(
		_("Unit {0} is new, workplace {1} starts no branch of route {2}. It starts with: {3}").format(
			unit_name, workplace, route, ", ".join(row.stage_name for row in starts_)
		)
	)


def stage_count(route):
	return len(route_doc(route).stages)


def stage(route, stage_no):
	stages = route_doc(route).stages
	if not 0 < (stage_no or 0) <= len(stages):
		frappe.throw(_("Route {0} has no stage {1}").format(route, stage_no))
	return stages[stage_no - 1]


def _serves(workplace, operation):
	return operation in {
		row.operation for row in frappe.get_cached_doc("Workplace", workplace).allowed_operations
	}


def served_stages(route, workplace):
	return [row for row in route_doc(route).stages if _serves(workplace, row.operation)]


def workplace_stage(route, workplace, stage_no, unit_name):
	due = stage(route, stage_no)
	if _serves(workplace, due.operation):
		return due
	served = served_stages(route, workplace)
	if not served:
		frappe.throw(_("Workplace {0} serves none of the stages of route {1}").format(workplace, route))
	frappe.throw(
		_("Unit {0} is due for: {1}. This workplace does: {2}").format(
			unit_name, due.stage_name, ", ".join(row.stage_name for row in served)
		)
	)


def _writable(route):
	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("write")
	return doc


@frappe.whitelist()
def activate(route: str):
	from erpnext.manufacturing.flow import printing, requirements

	doc = _writable(route)
	doc.check_complete()
	[requirements.check_layout(doc.name, row.bom) for row in doc.boms]
	[printing.check_route(doc.name, row.bom) for row in doc.boms]
	[
		_set_status(name, "Archived")
		for name in frappe.get_all(
			"Process Route",
			filters={"route_name": doc.route_name, "status": "Active", "name": ("!=", doc.name)},
			pluck="name",
		)
	]
	return _set_status(doc.name, "Active")


@frappe.whitelist()
def archive(route: str):
	return _set_status(_writable(route).name, "Archived")


def _set_status(route, status):
	doc = frappe.get_doc("Process Route", route)
	doc.status = status
	doc.save()
	return doc.name


@frappe.whitelist()
def new_version(route: str):
	source = _writable(route)
	copy = frappe.copy_doc(source)
	copy.update({"status": "Draft", "previous_version": source.name})
	copy.insert()
	return copy.name


@frappe.whitelist()
def stages_from_bom(bom: str):
	frappe.has_permission("BOM", "read", bom, throw=True)
	return [
		{"stage_name": row.operation, "operation": row.operation, "enters_stock": row.enters_stock or 0}
		for row in frappe.get_all(
			"BOM Operation",
			filters={"parent": bom, "parenttype": "BOM"},
			fields=["operation", "enters_stock"],
			order_by="idx asc",
		)
	]


def boms_operations(boms):
	return list(
		dict.fromkeys(
			frappe.get_all(
				"BOM Operation",
				filters={"parent": ("in", boms or [""]), "parenttype": "BOM"},
				pluck="operation",
				order_by="parent asc, idx asc",
			)
		)
	)


@frappe.whitelist()
def operations(boms: str | list):
	frappe.has_permission("Process Route", "read", throw=True)
	names = frappe.parse_json(boms)
	[frappe.has_permission("BOM", "read", bom, throw=True) for bom in names]
	return boms_operations(names)


@frappe.whitelist()
def suggested_boms(route: str):
	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("read")
	known = {row.operation for row in doc.stages}
	entry = doc.stock_operation()
	linked = [row.bom for row in doc.boms]
	links = [row for row in _active_links() if row.parent != doc.previous_version]
	fitting = [
		row
		for row in frappe.get_list(
			"BOM",
			filters={"docstatus": 1, "is_active": 1, **({"company": doc.company} if doc.company else {})},
			fields=["name", "item", "item_name"],
			order_by="is_default desc, creation desc",
			limit_page_length=0,
		)
		for found in [bom_operations(row.name)]
		if entry in found and found <= known
		if row.name not in linked
		if not _routes_of(row.name, links)
	]
	return [
		{
			**row,
			"skipped": [
				stage.stage_name
				for stage in doc.bom_stages()
				if stage.operation not in bom_operations(row.name)
			],
		}
		for row in fitting
	]


@frappe.whitelist()
def bom_problems(route: str):
	from erpnext.manufacturing.flow import printing, requirements, tiers

	doc = frappe.get_doc("Process Route", route)
	doc.check_permission("read")
	own = [row.bom for row in doc.boms if row.bom]
	picked = route_boms(route) if doc.status == "Active" else []
	return [
		{
			"bom": bom,
			"item_name": frappe.get_cached_value("BOM", bom, "item_name"),
			"problems": [
				*requirements.problems(route, bom),
				*tiers.problems(route, bom),
				*printing.problems(route, bom),
			],
		}
		for bom in dict.fromkeys([*own, *picked])
	]
