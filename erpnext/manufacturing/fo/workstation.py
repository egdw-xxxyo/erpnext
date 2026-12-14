import frappe


def new_barcode():
	return f"WS-{frappe.generate_hash(length=8).upper()}"


def assign_barcode(doc, method=None):
	doc.barcode = doc.get("barcode") or new_barcode()
