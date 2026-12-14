import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, time_diff_in_seconds

GROUPS = {
	"Employee": "employee",
	"Workplace": "workplace",
	"Operation": "operation",
	"Workstation": "workstation",
}
RESULTS = ("Passed", "Repair")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	group = GROUPS.get(filters.group_by or "Employee", "employee")
	rows = _with_items(_rows(filters))
	splits = _splits(filters)
	data = [_summary(key, members, splits) for key, members in _grouped(rows, (group, *splits)).items()]
	return _columns(filters.group_by or "Employee", group, splits), sorted(
		data, key=lambda r: (str(r.get("day") or ""), -r["units"])
	)


def _splits(filters):
	return tuple(
		field for field, wanted in (("day", filters.by_day), ("item_code", filters.by_item)) if wanted
	)


def _with_items(rows):
	parents = list({row.parent for row in rows})
	items = dict(
		frappe.get_all(
			"Production Unit",
			filters={"name": ("in", parents or [""])},
			fields=["name", "item_code"],
			as_list=True,
		)
	)
	return [{**row, "item_code": items.get(row.parent), "day": getdate(row.finished_on)} for row in rows]


def _rows(filters):
	conditions = {
		"parenttype": "Production Unit",
		"finished_on": ("between", [getdate(filters.from_date), add_days(getdate(filters.to_date), 1)]),
		"result": ("in", RESULTS),
	}
	optional = {key: filters.get(key) for key in ("employee", "workplace", "operation") if filters.get(key)}
	return frappe.get_all(
		"Production Unit Stage",
		filters={**conditions, **optional},
		fields=[
			"parent",
			"employee",
			"employee_name",
			"workplace",
			"operation",
			"workstation",
			"result",
			"qty",
			"started_on",
			"finished_on",
		],
	)


def _key(row, fields):
	return tuple(row.get(field) or "" for field in fields)


def _grouped(rows, fields):
	keys = {_key(row, fields) for row in rows}
	return {key: [row for row in rows if _key(row, fields) == key] for key in keys}


def _count(members, result):
	return sum(1 for row in members if row["result"] == result)


def _summary(keys, members, splits):
	key = keys[0]
	minutes = [
		time_diff_in_seconds(row["finished_on"], row["started_on"]) / 60
		for row in members
		if row["started_on"]
	]
	done = len(members)
	repaired = _count(members, "Repair")
	return {
		**dict(zip(splits, keys[1:], strict=True)),
		"key": key,
		"label": (members[0]["employee_name"] if members and members[0]["employee"] == key else key)
		or _("Not Set"),
		"units": len({row["parent"] for row in members}),
		"qty": sum(flt(row["qty"]) for row in members if row["result"] == "Passed"),
		"passed": _count(members, "Passed"),
		"repair": repaired,
		"repair_rate": flt(repaired * 100 / done, 1) if done else 0,
		"avg_minutes": flt(sum(minutes) / len(minutes), 1) if minutes else 0,
	}


def _split_columns():
	return {
		"day": {"fieldname": "day", "label": _("Date"), "fieldtype": "Date", "width": 100},
		"item_code": {
			"fieldname": "item_code",
			"label": _("Item"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 160,
		},
	}


def _columns(label, group, splits=()):
	options = {
		"employee": "Employee",
		"workplace": "Workplace",
		"operation": "Operation",
		"workstation": "Workstation",
	}[group]
	return [
		*(_split_columns()[split] for split in splits if split == "day"),
		{"fieldname": "key", "label": _(label), "fieldtype": "Link", "options": options, "width": 160},
		{"fieldname": "label", "label": _("Name"), "fieldtype": "Data", "width": 200},
		*(_split_columns()[split] for split in splits if split == "item_code"),
		{"fieldname": "units", "label": _("Units"), "fieldtype": "Int", "width": 90},
		{"fieldname": "qty", "label": _("Material Quantity"), "fieldtype": "Float", "width": 120},
		{
			"fieldname": "passed",
			"label": _("Passed", context="Production Shift"),
			"fieldtype": "Int",
			"width": 90,
		},
		{
			"fieldname": "repair",
			"label": _("Repair", context="Production Shift"),
			"fieldtype": "Int",
			"width": 90,
		},
		{"fieldname": "repair_rate", "label": _("Repair %"), "fieldtype": "Percent", "width": 100},
		{
			"fieldname": "avg_minutes",
			"label": _("Avg Minutes per Operation"),
			"fieldtype": "Float",
			"width": 150,
		},
	]
