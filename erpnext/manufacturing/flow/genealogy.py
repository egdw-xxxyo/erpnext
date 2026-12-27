import frappe
from frappe import _

from erpnext.manufacturing.flow import parts

MAX_DEPTH = 12
COMPONENT_FIELDS = [
	"parent",
	"item_code",
	"serial_no",
	"batch_no",
	"qty",
	"uom",
	"stage_no",
	"stage_name",
	"added_on",
	"from_rejected",
	"rewound_from",
	"returned",
	"returned_to",
]
UNFIT_FIELDS = [
	"item_code",
	"item_name",
	"serial_no",
	"batch_no",
	"qty",
	"uom",
	"stage_no",
	"stage_name",
	"employee_name",
	"added_on",
]
UNIT_FIELDS = [
	"name",
	"item_code",
	"serial_no",
	"status",
	"work_order",
	"was_repaired",
	"repair_note",
	"rewound_from",
	"branch",
	"merged_into",
]


def _unit_of_serial(serial_no):
	return serial_no and frappe.db.get_value("Serial No", serial_no, "production_unit")


def _unit_head(name):
	return frappe.db.get_value("Production Unit", name, UNIT_FIELDS, as_dict=True)


def unit_marks(head):
	return [
		": ".join(part for part in [_("Was under repair"), head.get("repair_note")] if part)
		if head.get("was_repaired")
		else "",
		_("Rewound from {0}").format(head.get("rewound_from")) if head.get("rewound_from") else "",
	]


def component_marks(row):
	return [
		_("Component from reject") if row.get("from_rejected") else "",
		_("Rewound from {0}").format(row.get("rewound_from")) if row.get("rewound_from") else "",
		_("Survived the reject, returned to {0}").format(row.get("returned_to"))
		if row.get("returned")
		else "",
	]


def unfit_mark(row):
	return _("Unfit, written off over the norm at stage {0}: {1}").format(
		row.get("stage_name"), row.get("employee_name") or "-"
	)


def _unfit(unit_name):
	return frappe.get_all(
		"Production Unit Nonconformity",
		filters={"parent": unit_name, "parenttype": "Production Unit"},
		fields=UNFIT_FIELDS,
		order_by="idx asc",
	)


def marks(*groups):
	return "; ".join(part for part in (mark for group in groups for mark in group) if part)


def _components(unit_name):
	return frappe.get_all(
		"Production Unit Component",
		filters={"parent": unit_name, "parenttype": "Production Unit"},
		fields=COMPONENT_FIELDS,
		order_by="stage_no asc, idx asc",
	)


def tree(unit_name, depth=0, seen=frozenset()):
	head = _unit_head(unit_name)
	if not head:
		return None
	if depth >= MAX_DEPTH or unit_name in seen:
		return {**head, "components": [], "parts": [], "truncated": True}
	visited = seen | {unit_name}
	return {
		**head,
		"item_name": frappe.get_cached_value("Item", head.item_code, "item_name") if head.item_code else None,
		"components": [_node(row, depth, visited) for row in _components(unit_name)],
		"unfit": _unfit(unit_name),
		"parts": [tree(name, depth + 1, visited) for name in parts.of(unit_name)],
	}


def _node(row, depth, seen):
	sub_unit = _unit_of_serial(row.serial_no)
	return {
		**row,
		"item_name": frappe.get_cached_value("Item", row.item_code, "item_name"),
		"unit": tree(sub_unit, depth + 1, seen) if sub_unit else None,
	}


def _where_used_once(filters):
	return frappe.get_all(
		"Production Unit Component",
		filters={**filters, "parenttype": "Production Unit"},
		fields=COMPONENT_FIELDS,
		order_by="added_on desc",
	)


def where_used(serial_no=None, batch_no=None, depth=0, seen=frozenset()):
	if not (serial_no or batch_no):
		frappe.throw(_("Give a serial number or a batch"))
	rows = _where_used_once({"serial_no": serial_no} if serial_no else {"batch_no": batch_no})
	return [_user(row, depth, seen) for row in rows if row.parent not in seen]


def _user(row, depth, seen):
	head = _unit_head(row.parent)
	joined = [_product(head.merged_into, depth + 1, seen | {row.parent})] if head.merged_into else []
	upper = (
		where_used(serial_no=head.serial_no, depth=depth + 1, seen=seen | {row.parent})
		if head.serial_no and depth < MAX_DEPTH
		else []
	)
	return {**row, "unit": head, "used_in": [*joined, *upper]}


def _product(unit_name, depth, seen):
	return _user(frappe._dict(dict.fromkeys(COMPONENT_FIELDS), parent=unit_name), depth, seen)


def _flatten(node, indent=0, parent=None, extra=()):
	if not node:
		return []
	key = node.get("name")
	head = {
		"id": key,
		"parent_id": parent,
		"indent": indent,
		"unit": key,
		"item_code": node.get("item_code"),
		"item_name": node.get("item_name"),
		"serial_no": node.get("serial_no"),
		"batch_no": None,
		"qty": 1,
		"stage_no": None,
		"status": node.get("status"),
		"mark": marks([node.get("branch") or ""], unit_marks(node), extra),
	}
	return [
		head,
		*[line for part in node.get("parts", []) for line in _flatten(part, indent + 1, key)],
		*[line for c in node.get("components", []) for line in _component_lines(c, indent + 1, key)],
		*[_unfit_line(row, number, indent + 1, key) for number, row in enumerate(node.get("unfit", []), 1)],
	]


def _unfit_line(row, number, indent, parent):
	return {
		"id": f"{parent}:unfit:{number}",
		"parent_id": parent,
		"indent": indent,
		"unit": None,
		"item_code": row.get("item_code"),
		"item_name": row.get("item_name"),
		"serial_no": row.get("serial_no"),
		"batch_no": row.get("batch_no"),
		"qty": row.get("qty"),
		"stage_no": row.get("stage_no"),
		"status": None,
		"mark": unfit_mark(row),
	}


def _component_lines(component, indent, parent):
	if component.get("unit"):
		return _flatten(component["unit"], indent, parent, component_marks(component))
	return [
		{
			"id": f"{parent}:{component.get('item_code')}:{component.get('serial_no') or component.get('batch_no') or ''}",
			"parent_id": parent,
			"indent": indent,
			"unit": None,
			"item_code": component.get("item_code"),
			"item_name": component.get("item_name"),
			"serial_no": component.get("serial_no"),
			"batch_no": component.get("batch_no"),
			"qty": component.get("qty"),
			"stage_no": component.get("stage_no"),
			"status": None,
			"mark": marks(component_marks(component)),
		}
	]


def lines(unit_name):
	return _flatten(tree(unit_name))


def resolve(code):
	code = (code or "").strip()
	if frappe.db.exists("Production Unit", code):
		return {"unit": code}
	if frappe.db.exists("Serial No", code):
		return {"unit": _unit_of_serial(code), "serial_no": code}
	if frappe.db.exists("Batch", code):
		return {"batch_no": code}
	frappe.throw(_("{0} is not a production unit, serial number or batch").format(code))


@frappe.whitelist()
def unit_tree(unit: str):
	frappe.has_permission("Production Unit", "read", unit, throw=True)
	return tree(unit)


@frappe.whitelist()
def used_in(serial_no: str | None = None, batch_no: str | None = None):
	frappe.has_permission("Production Unit", "read", throw=True)
	return where_used(serial_no=serial_no or None, batch_no=batch_no or None)
