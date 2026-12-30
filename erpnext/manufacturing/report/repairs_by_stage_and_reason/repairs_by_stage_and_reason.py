from collections import Counter

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.utils import add_days, getdate, nowdate

NO_REASON = "—"


def _rows(filters):
	stage = frappe.qb.DocType("Production Unit Stage")
	unit = frappe.qb.DocType("Production Unit")
	optional = [
		column == value
		for column, value in (
			(stage.operation, filters.get("operation")),
			(stage.repair_reason, filters.get("repair_reason")),
			(unit.route, filters.get("route")),
		)
		if value
	]
	query = (
		frappe.qb.from_(stage)
		.join(unit)
		.on(unit.name == stage.parent)
		.select(
			stage.finished_on,
			stage.parent.as_("unit"),
			unit.item_code,
			unit.route,
			stage.stage_no,
			stage.stage_name,
			stage.operation,
			stage.repair_reason,
			stage.reason,
			stage.employee_name,
			stage.workplace,
		)
		.where(stage.parenttype == "Production Unit")
		.where(stage.result == "Repair")
		.where(stage.finished_on >= getdate(filters.from_date))
		.where(stage.finished_on < add_days(getdate(filters.to_date), 1))
		.orderby(stage.finished_on, order=frappe.qb.desc)
	)
	return (query.where(Criterion.all(optional)) if optional else query).run(as_dict=True)


def _summary_columns():
	return [
		{"fieldname": "stage_name", "label": _("Stage"), "fieldtype": "Data", "width": 220},
		{
			"fieldname": "operation",
			"label": _("Operation"),
			"fieldtype": "Link",
			"options": "Operation",
			"width": 180,
		},
		{"fieldname": "repair_reason", "label": _("Repair Reason"), "fieldtype": "Data", "width": 220},
		{"fieldname": "count", "label": _("Repairs"), "fieldtype": "Int", "width": 100},
		{"fieldname": "share", "label": _("Share, %"), "fieldtype": "Float", "precision": 1, "width": 100},
	]


def _detail_columns():
	return [
		{"fieldname": "finished_on", "label": _("Date"), "fieldtype": "Datetime", "width": 150},
		{
			"fieldname": "unit",
			"label": _("Unit"),
			"fieldtype": "Link",
			"options": "Production Unit",
			"width": 120,
		},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "stage_name", "label": _("Stage"), "fieldtype": "Data", "width": 200},
		{"fieldname": "repair_reason", "label": _("Repair Reason"), "fieldtype": "Data", "width": 200},
		{"fieldname": "reason", "label": _("Comment"), "fieldtype": "Data", "width": 240},
		{"fieldname": "employee_name", "label": _("Employee"), "fieldtype": "Data", "width": 160},
		{
			"fieldname": "workplace",
			"label": _("Workplace"),
			"fieldtype": "Link",
			"options": "Workplace",
			"width": 160,
		},
	]


def _summary(rows):
	counts = Counter((r.stage_name, r.operation, r.repair_reason or NO_REASON) for r in rows)
	total = sum(counts.values()) or 1
	return [
		{
			"stage_name": stage_name,
			"operation": operation,
			"repair_reason": reason,
			"count": count,
			"share": round(100.0 * count / total, 1),
		}
		for (stage_name, operation, reason), count in counts.most_common()
	]


def _chart(rows):
	counts = Counter(r.repair_reason or NO_REASON for r in rows).most_common(12)
	if not counts:
		return None
	return {
		"data": {
			"labels": [label for label, _count in counts],
			"datasets": [{"name": _("Repairs"), "values": [count for _label, count in counts]}],
		},
		"type": "bar",
	}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_days(nowdate(), -30))
	filters.to_date = getdate(filters.to_date or nowdate())
	rows = _rows(filters)
	if filters.view == "Detail":
		return _detail_columns(), rows, None, _chart(rows)
	return _summary_columns(), _summary(rows), None, _chart(rows)
