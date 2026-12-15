import frappe

from erpnext.patches.setup_custom_fields import create_production_unit_fields

SINCE = "2026-12-15"


def execute():
	create_production_unit_fields()
	frappe.db.sql(
		"""update `tabBatch` b
		set b.measured_km = 0, b.needs_measurement = 1
		where b.reference_doctype = 'Purchase Receipt'
		and b.qc_status is not null and b.qc_status != ''
		and b.creation >= %(since)s
		and ifnull(b.needs_measurement, 0) = 0
		and ifnull(b.reel_km, 0) > 0
		and b.reel_km = b.measured_km
		and not exists (select 1 from `tabOTDR Measurement` m where m.serial_no = b.name)""",
		{"since": SINCE},
	)
