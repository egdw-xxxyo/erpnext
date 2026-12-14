import frappe
from frappe import _

from erpnext.manufacturing.flow import genealogy


def columns():
	return [
		{"fieldname": "label", "label": _("Unit or Component"), "fieldtype": "Data", "width": 260},
		{
			"fieldname": "unit",
			"label": _("Production Unit"),
			"fieldtype": "Link",
			"options": "Production Unit",
			"width": 130,
		},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 160},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 180},
		{
			"fieldname": "serial_no",
			"label": _("Serial No"),
			"fieldtype": "Link",
			"options": "Serial No",
			"width": 140,
		},
		{"fieldname": "batch_no", "label": _("Batch"), "fieldtype": "Link", "options": "Batch", "width": 140},
		{"fieldname": "qty", "label": _("Quantity"), "fieldtype": "Float", "width": 90},
		{"fieldname": "stage_no", "label": _("Stage"), "fieldtype": "Int", "width": 70},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "mark", "label": _("Mark"), "fieldtype": "Data", "width": 220},
	]


def _labelled(row):
	return {
		**row,
		"label": row.get("unit") or row.get("serial_no") or row.get("batch_no") or row.get("item_code"),
		"status": _(row["status"], context="Production Unit") if row.get("status") else "",
	}


def _used_lines(entries, indent=0, parent=None):
	return [
		line
		for entry in entries
		for line in [
			{
				"id": f"{parent}>{entry['parent']}",
				"parent_id": parent,
				"indent": indent,
				"unit": entry["parent"],
				"item_code": entry["unit"].item_code,
				"item_name": frappe.get_cached_value("Item", entry["unit"].item_code, "item_name")
				if entry["unit"].item_code
				else None,
				"serial_no": entry["unit"].serial_no,
				"batch_no": entry.get("batch_no"),
				"qty": entry.get("qty"),
				"stage_no": entry.get("stage_no"),
				"status": entry["unit"].status,
				"mark": genealogy.marks(
					genealogy.unit_marks(entry["unit"]), genealogy.component_marks(entry)
				),
			},
			*_used_lines(entry["used_in"], indent + 1, f"{parent}>{entry['parent']}"),
		]
	]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.code:
		return columns(), []
	found = genealogy.resolve(filters.code)
	if filters.direction == "Where Used":
		serial_no = found.get("serial_no") or (
			found.get("unit") and frappe.db.get_value("Production Unit", found["unit"], "serial_no")
		)
		batch_no = found.get("batch_no")
		rows = (
			_used_lines(genealogy.where_used(serial_no=serial_no, batch_no=batch_no))
			if serial_no or batch_no
			else []
		)
	else:
		if not found.get("unit"):
			frappe.throw(_("{0} was not made as a production unit: choose Where Used").format(filters.code))
		rows = genealogy.lines(found["unit"])
	return columns(), [_labelled(row) for row in rows]
