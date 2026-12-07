import frappe


def execute():
	"""The RP2040 profile default put the serial record at flash base + 0x7F000, but the hub
	firmware reads the last sector of its 2 MB flash (0x101FF000), so written serials never
	showed on the board. Move profiles still on the wrong default."""
	if not frappe.db.table_exists("Flashing Profile"):
		return
	frappe.db.set_value(
		"Flashing Profile",
		{"family_id": "0xE48BFF56", "serial_offset": "0x7F000"},
		"serial_offset",
		"0x1FF000",
		update_modified=False,
	)
