import frappe
from frappe.utils import flt

from erpnext.patches.setup_custom_fields import create_production_unit_fields


def _receipt_rows():
	return frappe.db.sql(
		"""
		select batch_no, sum(qty * ifnull(nullif(conversion_factor, 0), 1)) as km
		from `tabPurchase Receipt Item`
		where docstatus < 2 and ifnull(batch_no, '') != ''
		group by batch_no
		""",
		as_dict=True,
	)


def _stock_entry_rows():
	return frappe.db.sql(
		"""
		select sed.batch_no, sum(sed.qty * ifnull(nullif(sed.conversion_factor, 0), 1)) as km
		from `tabStock Entry Detail` sed
		join `tabStock Entry` se on se.name = sed.parent
		where sed.docstatus < 2 and se.purpose = 'Material Receipt'
			and ifnull(sed.batch_no, '') != '' and ifnull(sed.t_warehouse, '') != ''
		group by sed.batch_no
		""",
		as_dict=True,
	)


def execute():
	create_production_unit_fields()
	lengths = {row.batch_no: flt(row.km, 3) for row in [*_stock_entry_rows(), *_receipt_rows()]}
	reels = frappe.get_all(
		"Batch",
		filters={"qc_status": ("is", "set"), "name": ("in", list(lengths) or [""])},
		or_filters=[["reel_km", "is", "not set"], ["reel_km", "=", 0]],
		pluck="name",
	)
	[frappe.db.set_value("Batch", name, "reel_km", lengths[name], update_modified=False) for name in reels]
