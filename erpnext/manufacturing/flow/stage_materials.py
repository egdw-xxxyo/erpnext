import frappe
from frappe.utils import flt

from erpnext.manufacturing.flow import engine, requirements


def _kind(row):
	return "blank" if row.blank else "scan" if row.scan else "auto"


def view(unit_name):
	unit = frappe.get_doc("Production Unit", unit_name)
	row = engine.open_row(unit)
	if not row:
		return None
	return {
		"stage": row.stage_name,
		"items": [
			{
				"item_code": item.item_code,
				"item_name": item.item_name,
				"qty": flt(item.qty, 6),
				"uom": item.uom,
				"kind": _kind(item),
				"installed": requirements.installed(unit, row.stage_no, item.item_code),
			}
			for item in requirements._stage_rows(unit, row.stage_no)
		],
	}


def session_panel(session):
	unit = session.linked("Production Unit")
	found = view(unit) if unit and frappe.db.exists("Production Unit", unit) else None
	return {"materials": found if found and found["items"] else None}
