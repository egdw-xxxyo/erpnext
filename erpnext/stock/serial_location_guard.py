"""A serial number is one unit in one place: it cannot leave a warehouse it is not in.

`serial_receipt_guard` counts the moves of a serial over all warehouses, so a transfer (out of one
warehouse, into another) never changes that count and a second identical transfer slips through: the unit
then exists twice in stock. This guard counts the posted moves of each serial per warehouse instead.
"""

import frappe
from frappe import _

from erpnext.stock.serial_duplicate_guard import _bundle_serials, _split
from erpnext.stock.serial_receipt_guard import _posting_datetime


def _balances(serials, until, exclude_voucher):
	"""`{(serial, warehouse): net}` over posted bundles up to `until`."""
	rows = frappe.db.sql(
		"""
		SELECT sbe.serial_no, sbe.warehouse, SUM(sbe.qty) AS net
		FROM `tabSerial and Batch Entry` sbe
		JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
		WHERE sbe.serial_no IN %(serials)s
		  AND sbb.docstatus = 1 AND sbb.is_cancelled = 0
		  AND sbb.posting_datetime <= %(until)s
		  AND sbb.voucher_no != %(exclude)s
		GROUP BY sbe.serial_no, sbe.warehouse
		""",
		{"serials": list(serials), "until": until, "exclude": exclude_voucher or ""},
		as_dict=True,
	)
	return {(row.serial_no, row.warehouse): float(row.net or 0) for row in rows}


def validate_serials_at_source(doc, method=None):
	"""`doc_events` before_submit on Stock Entry: every serial leaving a warehouse is currently in it."""
	rows = [row for row in doc.get("items") or [] if row.get("s_warehouse")]
	if not rows:
		return

	bundle_serials = _bundle_serials(doc)
	wanted = {}
	for row in rows:
		serials = set(_split(row.get("serial_no")))
		serials.update(bundle_serials.get(row.get("serial_and_batch_bundle"), []))
		for serial in serials:
			wanted[(serial, row.s_warehouse)] = row

	if not wanted:
		return

	balances = _balances({serial for serial, _w in wanted}, _posting_datetime(doc), doc.name)
	problems = [
		_("Row {0}: Serial No {1} is not in {2}").format(row.idx, serial, warehouse)
		for (serial, warehouse), row in wanted.items()
		if balances.get((serial, warehouse), 0) < 1
	]
	if problems:
		frappe.throw("<br>".join(sorted(problems)), title=_("Serial number is not in the source warehouse"))
