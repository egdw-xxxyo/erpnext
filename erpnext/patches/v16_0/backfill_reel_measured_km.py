import frappe

from erpnext.patches.setup_custom_fields import create_production_unit_fields


def execute():
	create_production_unit_fields()
	frappe.db.sql(
		"""update `tabBatch` set measured_km = reel_km
		where qc_status is not null and qc_status != '' and ifnull(reel_km, 0) > 0 and ifnull(measured_km, 0) = 0"""
	)
	frappe.db.sql(
		"""update `tabBatch` set reel_km = 0
		where qc_status is not null and qc_status != '' and reel_km = measured_km"""
	)
	frappe.db.sql(
		"""update `tabBatch` b join `tabPurchase Receipt` d on d.name = b.reference_name
		set b.awaiting_posting = d.docstatus != 1
		where b.reference_doctype = 'Purchase Receipt'"""
	)
	frappe.db.sql(
		"""update `tabBatch` b join `tabStock Entry` d on d.name = b.reference_name
		set b.awaiting_posting = d.docstatus != 1
		where b.reference_doctype = 'Stock Entry'"""
	)
