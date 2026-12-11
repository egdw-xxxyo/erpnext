"""Manufacturer of a serial number, taken from the item's «Торгова марка» attribute.

The brand is encoded in the serial itself (`{ATTR:Торгова марка}` in the serial template), so
it is read from the variant item and stored on the Serial No for display and filtering.
"""

import frappe

BRAND_ATTRIBUTE = "Торгова марка"
FIELD = "manufacturer_brand"


def get_item_brand(item_code):
	if not item_code:
		return None

	return frappe.db.get_value(
		"Item Variant Attribute",
		{"parent": item_code, "parenttype": "Item", "attribute": BRAND_ATTRIBUTE},
		"attribute_value",
	)


def set_serial_manufacturer(doc, method=None):
	brand = get_item_brand(doc.get("item_code"))
	if brand:
		doc.set(FIELD, brand)


def backfill_serial_manufacturer():
	"""Fill existing serials; one UPDATE for all of them."""
	frappe.db.sql(
		"""
		UPDATE `tabSerial No` sn
		JOIN `tabItem Variant Attribute` iva
			ON iva.parent = sn.item_code AND iva.parenttype = 'Item' AND iva.attribute = %s
		SET sn.manufacturer_brand = iva.attribute_value
		WHERE IFNULL(sn.manufacturer_brand, '') != iva.attribute_value
		""",
		BRAND_ATTRIBUTE,
	)
