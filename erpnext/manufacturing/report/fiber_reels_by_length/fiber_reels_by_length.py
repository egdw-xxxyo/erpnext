import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnext.manufacturing.fo.reels import THICKNESS_ATTRIBUTE
from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import get_auto_batch_nos

BY_REEL = "By Reel"
DEFAULT_RANGES = "5, 10, 25, 50"
RETURNED = "Returned"
STATUSES = ("Needs Inspection", "Passed", "Failed", RETURNED)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.attribute = filters.attribute or THICKNESS_ATTRIBUTE
	filters.attribute_value = filters.attribute_value or filters.thickness
	reels = [reel for reel in _reels(filters) if (reel.km > 0 or filters.show_empty) and _fits(reel, filters)]
	summary = [*_unmeasured_summary(reels), *_gap_summary(reels)]
	if filters.view == BY_REEL:
		return _reel_columns(filters.attribute), reels, None, None, summary
	empty = [(0, 0)] if filters.show_empty else []
	return (
		_range_columns(filters.attribute),
		_range_rows(reels, [*empty, *_bounds(filters.ranges)]),
		None,
		None,
		summary,
	)


def _unmeasured_summary(reels):
	unmeasured = [reel for reel in reels if reel.needs_measurement]
	if not unmeasured:
		return []
	return [
		{
			"label": _("Needs measurement, reels"),
			"value": len(unmeasured),
			"datatype": "Int",
			"indicator": "Orange",
		},
		{
			"label": _("Needs measurement, km"),
			"value": flt(sum(reel.km for reel in unmeasured), 3),
			"datatype": "Float",
			"indicator": "Orange",
		},
	]


def _gap_summary(reels):
	compared = [reel for reel in reels if reel.gap_km is not None]
	if not compared:
		return []
	short = [reel for reel in compared if reel.gap_km < 0]
	gap = flt(sum(reel.gap_km for reel in compared), 3)
	return [
		{"label": _("Reels with manufacturer's length"), "value": len(compared), "datatype": "Int"},
		{
			"label": _("Shorter than stated"),
			"value": len(short),
			"datatype": "Int",
			"indicator": "Red" if short else "Green",
		},
		{
			"label": _("Actual minus manufacturer's, km"),
			"value": gap,
			"datatype": "Float",
			"indicator": "Red" if gap < 0 else "Green",
		},
	]


def _fits(reel, filters):
	return (
		(not filters.min_km or reel.km >= flt(filters.min_km))
		and (not filters.max_km or reel.km <= flt(filters.max_km))
		and (not filters.warehouse or reel.warehouse == filters.warehouse)
	)


def _status_label(status):
	return _("Returned from Reject") if status == RETURNED else _(status, context="Batch")


def _status(reel):
	return RETURNED if reel.qc_status == "Failed" and reel.returned_from_reject else reel.qc_status


def _batches(filters):
	conditions = [
		["qc_status", "is", "set"],
		["disabled", "=", 0],
		*(
			[field, operator, value]
			for field, operator, value in (
				("item", "=", filters.item_code),
				("supplier", "=", filters.supplier),
				("batch_manufacturer", "=", filters.manufacturer),
				(
					"item",
					"in",
					filters.attribute_value
					and (_with_value(filters.attribute, filters.attribute_value) or [""]),
				),
				("needs_measurement", "=", filters.needs_measurement and 1),
				("creation", ">=", filters.from_date),
				("creation", "<", filters.to_date and frappe.utils.add_days(filters.to_date, 1)),
			)
			if value
		),
	]
	return frappe.get_list(
		"Batch",
		filters=conditions,
		fields=[
			"name",
			"item",
			"supplier",
			"creation",
			"qc_status",
			"returned_from_reject",
			"batch_manufacturer",
			"reel_km",
			"measured_km",
			"needs_measurement",
		],
		order_by="creation desc",
		limit_page_length=0,
	)


def _as_list(value):
	return frappe.parse_json(value) if isinstance(value, str) and value.startswith("[") else value


def _with_value(attribute, value):
	values = _as_list(value)
	return frappe.get_all(
		"Item Variant Attribute",
		filters={
			"parenttype": "Item",
			"attribute": attribute,
			"attribute_value": ("in", values) if isinstance(values, list) else values,
		},
		pluck="parent",
	)


@frappe.whitelist()
def attribute_options(attribute: str | None = None, txt: str | None = None):
	frappe.has_permission("Batch", "read", throw=True)
	values = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": attribute or THICKNESS_ATTRIBUTE, "parenttype": "Item Attribute"},
		fields=["attribute_value"],
		order_by="idx",
		pluck="attribute_value",
	)
	return [{"value": value, "description": ""} for value in values if (txt or "").lower() in value.lower()]


def _attribute_values(attribute, items):
	return dict(
		frappe.get_all(
			"Item Variant Attribute",
			filters={
				"parenttype": "Item",
				"attribute": attribute,
				"parent": ("in", list(items) or [""]),
			},
			fields=["parent", "attribute_value"],
			as_list=True,
		)
	)


def _wip_warehouses():
	return {name for name in frappe.get_all("Production Line", pluck="wip_warehouse") if name}


def _stock(reels, company):
	if not reels:
		return {}
	own = set(frappe.get_all("Warehouse", filters={"company": company} if company else {}, pluck="name"))
	allowed = own - _wip_warehouses()
	rows = [
		row
		for item in {reel.item for reel in reels}
		for row in get_auto_batch_nos(
			frappe._dict(
				item_code=item,
				batch_no=[reel.name for reel in reels if reel.item == item],
				ignore_reserved_stock=True,
			)
		)
		or []
	]
	kept = [row for row in rows if row.warehouse in allowed]
	return {
		name: (sum(flt(row.qty) for row in mine), ", ".join(sorted({row.warehouse for row in mine})))
		for name in {row.batch_no for row in kept}
		for mine in [[row for row in kept if row.batch_no == name and flt(row.qty) > 0]]
	}


def _held(reels):
	rows = frappe.get_all(
		"Production Unit Component",
		filters={"batch_no": ("in", [reel.name for reel in reels] or [""]), "reserved": 1},
		fields=["batch_no", "qty"],
	)
	return {
		name: sum(flt(row.qty) for row in rows if row.batch_no == name) for name in {r.batch_no for r in rows}
	}


def _reels(filters):
	batches = [reel for reel in _batches(filters) if not filters.status or _status(reel) == filters.status]
	stock, held = _stock(batches, filters.company), _held(batches)
	attribute_values = _attribute_values(filters.attribute, {reel.item for reel in batches})
	return [
		frappe._dict(
			reel=reel.name,
			item_code=reel.item,
			status_key=_status(reel),
			status=_status_label(_status(reel)),
			km=flt(km, 3),
			held=flt(held.get(reel.name), 3),
			nominal_km=flt(reel.reel_km, 3) or None,
			measured_km=flt(reel.measured_km, 3) or None,
			needs_measurement=cint(reel.needs_measurement),
			gap_km=flt(reel.measured_km - reel.reel_km, 3) if reel.measured_km and reel.reel_km else None,
			warehouse=warehouse,
			attribute_value=attribute_values.get(reel.item),
			manufacturer=reel.batch_manufacturer,
			supplier=reel.supplier,
			received_on=reel.creation.date(),
		)
		for reel in batches
		for km, warehouse in [stock.get(reel.name, (0, ""))]
	]


def _bounds(text):
	values = [flt(part) for part in (text or DEFAULT_RANGES).replace(";", ",").split(",")]
	bounds = sorted({value for value in values if value > 0})
	return list(zip([0, *bounds], [*bounds, None], strict=True))


def _range_label(low, high):
	if high == 0:
		return _("Empty Reels")
	return (
		_("over {0} km").format(f"{low:g}")
		if high is None
		else _("{0}–{1} km").format(f"{low:g}", f"{high:g}")
	)


def _in_range(reel, low, high):
	if high == 0:
		return reel.km <= 0
	return reel.km > low and (high is None or reel.km <= high)


def _sums(prefix, reels):
	return {f"{prefix}_reels": len(reels), f"{prefix}_km": flt(sum(reel.km for reel in reels), 3)}


def _range_row(low, high, mine):
	return {
		"name": f"range-{low:g}-{high}",
		"indent": 0,
		"range": _range_label(low, high),
		"low": low,
		"high": high,
		**{
			key: value
			for status in STATUSES
			for key, value in _sums(
				frappe.scrub(status), [reel for reel in mine if reel.status_key == status]
			).items()
		},
		**_sums("total", mine),
		**_sums("unmeasured", [reel for reel in mine if reel.needs_measurement]),
	}


def _reel_row(reel, parent):
	return {
		**reel,
		"name": reel.reel,
		"parent": parent,
		"indent": 1,
		"range": reel.reel,
		f"{frappe.scrub(reel.status_key)}_km": reel.km,
		"total_km": reel.km,
		"unmeasured_km": reel.km if reel.needs_measurement else None,
	}


def _range_rows(reels, bounds):
	return [
		row
		for low, high in bounds
		for mine in [sorted((reel for reel in reels if _in_range(reel, low, high)), key=lambda r: -r.km)]
		for parent in [_range_row(low, high, mine)]
		for row in [parent, *(_reel_row(reel, parent["name"]) for reel in mine)]
	]


def _pair(prefix, label):
	return [
		{
			"fieldname": f"{prefix}_reels",
			"label": _("{0}, reels").format(label),
			"fieldtype": "Int",
			"width": 190,
		},
		{
			"fieldname": f"{prefix}_km",
			"label": _("{0}, km").format(label),
			"fieldtype": "Float",
			"precision": 1,
			"width": 190,
		},
	]


def _range_columns(attribute):
	details = {"reel", "status", "km"}
	return [
		{"fieldname": "range", "label": _("Fiber Left"), "fieldtype": "Data", "width": 170},
		*(column for status in STATUSES for column in _pair(frappe.scrub(status), _status_label(status))),
		*_pair("total", _("Total")),
		*_pair("unmeasured", _("Needs measurement")),
		*(column for column in _reel_columns(attribute) if column["fieldname"] not in details),
	]


def _reel_columns(attribute):
	return [
		{"fieldname": "reel", "label": _("Reel"), "fieldtype": "Link", "options": "Batch", "width": 160},
		{"fieldname": "item_code", "label": _("Fiber"), "fieldtype": "Link", "options": "Item", "width": 180},
		{"fieldname": "status", "label": _("Incoming Inspection"), "fieldtype": "Data", "width": 150},
		{"fieldname": "km", "label": _("Left, km"), "fieldtype": "Float", "precision": 1, "width": 100},
		{
			"fieldname": "held",
			"label": _("Being Wound, km"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 130,
		},
		{
			"fieldname": "nominal_km",
			"label": _("Manufacturer's, km"),
			"fieldtype": "Float",
			"precision": 3,
			"width": 130,
		},
		{
			"fieldname": "measured_km",
			"label": _("Actual (measured), km"),
			"fieldtype": "Float",
			"precision": 3,
			"width": 150,
		},
		{
			"fieldname": "gap_km",
			"label": _("Difference, km"),
			"fieldtype": "Float",
			"precision": 3,
			"width": 120,
		},
		{"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Data", "width": 160},
		{"fieldname": "attribute_value", "label": _(attribute), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "manufacturer",
			"label": _("Manufacturer"),
			"fieldtype": "Link",
			"options": "Manufacturer",
			"width": 140,
		},
		{
			"fieldname": "supplier",
			"label": _("Supplier"),
			"fieldtype": "Link",
			"options": "Supplier",
			"width": 140,
		},
		{"fieldname": "received_on", "label": _("Received On"), "fieldtype": "Date", "width": 110},
	]
