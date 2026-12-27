import frappe
from frappe import _
from frappe.utils import nowdate

from erpnext.manufacturing.flow import actions, engine, labels, post_checklist, requirements, routes, stock

OK = "CMD-PU-BLANK-OK"
BAD = "CMD-PU-BLANK-BAD"
COMMANDS = {
	OK: (
		"Заготовка годна: етикетка",
		"Етап виробу: заготовка годна, система заводить виріб і друкує етикетку",
	),
	BAD: ("Заготовка — брак", "Етап виробу: заготовка непридатна, списується зі складу"),
}


def _blank_rows(route):
	doc = routes.route_doc(route)
	branches = {row.branch_name: row for row in requirements.blank_branches(route)}
	return [(stage, branches[stage.branch]) for stage in doc.stages if stage.branch in branches]


def _items(route, branch):
	return list(
		dict.fromkeys(
			code
			for bom in routes.route_boms(route, is_active=1)
			for code in requirements._blanks_of(route, branch, bom)
		)
	)


def served(workplace):
	if not workplace:
		return []
	active = frappe.get_all("Process Route", filters={"status": "Active"}, pluck="name")
	return [
		frappe._dict(route=route, stage=stage, blanks=_items(route, branch))
		for route in active
		for stage, branch in _blank_rows(route)
		if routes._serves(workplace, stage.operation)
	]


def choices(workplace):
	return list(dict.fromkeys(item for found in served(workplace) for item in found.blanks))


def _place(workplace, base_item):
	found = [row for row in served(workplace) if base_item in row.blanks]
	if not found:
		frappe.throw(_("Workplace {0} does not mark {1}").format(workplace, base_item))
	return found[0]


def _chosen(workplace, base_item):
	if base_item:
		return base_item
	items = choices(workplace)
	if len(items) != 1:
		frappe.throw(_("Choose which blank you are marking: {0}").format(", ".join(items) or "-"))
	return items[0]


def _checklist(place, workplace, base_item):
	return post_checklist.of_stage(place.route, place.stage, workplace, base_item, base_item, [OK])


def checklist_post(session):
	from erpnext.manufacturing.flow import post_flow, scanner

	if session.script != post_flow.NAME or (session.state or scanner.IDLE) != scanner.IDLE:
		return None
	places = served(session.workplace)
	items = list(dict.fromkeys(item for place in places for item in place.blanks))
	base_item = session.context.get("base_item") or (items[0] if len(items) == 1 else None)
	place = next((row for row in places if base_item in row.blanks), None)
	return _checklist(place, session.workplace, base_item) if place else None


@engine.atomic
def accept(workplace, base_item, employee):
	base_item = _chosen(workplace, base_item)
	place = _place(workplace, base_item)
	post = _checklist(place, workplace, base_item)
	passed = post_checklist.before(post, place.stage)
	unit = frappe.get_doc("Production Unit", labels.new_free_unit(base_item))
	unit.db_set({"marked_by": employee})
	notes = actions.run_for(
		place.route,
		actions.AFTER_PASS,
		place.stage,
		unit=unit,
		row=frappe._dict(workplace=workplace, employee=employee),
	)
	post_checklist.close(post, "Production Unit", unit.name, employee)
	return unit.name, base_item, [*passed, *notes]


def _warehouse(item_code, company):
	return frappe.db.get_value(
		"Item Default", {"parent": item_code, "company": company}, "default_warehouse"
	) or frappe.db.get_single_value("Stock Settings", "default_warehouse")


@engine.atomic
def reject(workplace, base_item, employee):
	base_item = _chosen(workplace, base_item)
	place = _place(workplace, base_item)
	company = frappe.db.get_value("Workplace", workplace, "company")
	warehouse = _warehouse(base_item, company)
	if not warehouse:
		frappe.throw(_("Set the default warehouse of {0} to write the blank off").format(base_item))
	entry = stock._submit(
		stock._entry(
			"Material Issue",
			company,
			[{"item_code": base_item, "qty": 1, "s_warehouse": warehouse}],
			_("Blank rejected at marking on {0}, {1}").format(workplace, nowdate()),
		)
	)
	notes = actions.run_for(
		place.route,
		actions.BLANK_REJECTED,
		place.stage,
		item_code=base_item,
		stock_entry=entry,
		row=frappe._dict(workplace=workplace, employee=employee),
	)
	post_checklist.close(_checklist(place, workplace, base_item), "Stock Entry", entry, employee)
	return base_item, entry, notes


def session_panel(session):
	from erpnext.manufacturing.flow import post_flow

	if session.script != post_flow.NAME:
		return {}
	items = choices(session.workplace)
	if not items:
		return {"hidden_commands": list(COMMANDS), "hidden_fields": ["base_item"]}
	return {
		"blank": {
			"items": items,
			"chosen": session.context.get("base_item") or (items[0] if len(items) == 1 else None),
		}
	}
