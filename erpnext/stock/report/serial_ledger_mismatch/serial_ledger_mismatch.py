import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{
			"label": _("Serial No"),
			"fieldname": "serial_no",
			"fieldtype": "Link",
			"options": "Serial No",
			"width": 190,
		},
		{
			"label": _("Item Code"),
			"fieldname": "item_code",
			"fieldtype": "Link",
			"options": "Item",
			"width": 180,
		},
		{
			"label": _("Warehouse"),
			"fieldname": "warehouse",
			"fieldtype": "Link",
			"options": "Warehouse",
			"width": 200,
		},
		{"label": _("Ledger Qty"), "fieldname": "net", "fieldtype": "Float", "width": 100},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 100},
		{
			"label": _("Serial No Warehouse"),
			"fieldname": "serial_warehouse",
			"fieldtype": "Link",
			"options": "Warehouse",
			"width": 200,
		},
		{"label": _("Problem"), "fieldname": "problem", "fieldtype": "Data", "width": 260},
	]


def get_data(filters):
	conditions = ""
	if filters.item_code:
		conditions += " AND sbe.item_code = %(item_code)s"
	if filters.warehouse:
		conditions += " AND sbe.warehouse = %(warehouse)s"

	rows = frappe.db.sql(
		f"""
		SELECT sbe.serial_no, sbe.item_code, sbe.warehouse, SUM(sbe.qty) AS net,
			sn.status, sn.warehouse AS serial_warehouse
		FROM `tabSerial and Batch Entry` sbe
		JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
		LEFT JOIN `tabSerial No` sn ON sn.name = sbe.serial_no
		WHERE sbe.serial_no IS NOT NULL AND sbe.serial_no != ''
		  AND sbb.docstatus = 1 AND sbb.is_cancelled = 0 {conditions}
		GROUP BY sbe.serial_no, sbe.item_code, sbe.warehouse
		HAVING net != 0
		""",
		filters,
		as_dict=True,
	)

	data = []
	for row in rows:
		if row.net < 0 or row.net > 1:
			row.problem = _("Ledger quantity is not 0 or 1")
		elif row.status != "Active" or row.serial_warehouse != row.warehouse:
			row.problem = _("Ledger says in stock, Serial No says otherwise")
		else:
			continue
		data.append(row)
	return data
