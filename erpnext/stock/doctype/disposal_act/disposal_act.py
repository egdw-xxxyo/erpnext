from functools import reduce

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from erpnext.stock.doctype.batch.batch import get_batch_qty


def _characteristics(batch_no):
	rows = frappe.get_all(
		"Batch Attribute",
		filters={"parent": batch_no, "parenttype": "Batch"},
		fields=["attribute", "attribute_value"],
		order_by="idx",
	)
	return ", ".join(f"{row.attribute}: {row.attribute_value}" for row in rows if row.attribute_value)


def _batch_rows(item, warehouse):
	found = get_batch_qty(item_code=item.item_code, warehouse=warehouse) or []
	held = [row for row in found if flt(row.get("qty")) > 0]
	details = {
		row.name: row
		for row in frappe.get_all(
			"Batch",
			filters={"name": ("in", [row.get("batch_no") for row in held] or [""])},
			fields=["name", "disposal_reason", "disposal_comment"],
		)
	}
	return [
		{
			"item_code": item.item_code,
			"batch_no": row.get("batch_no"),
			"qty": flt(row.get("qty")),
			"uom": item.stock_uom,
			"reason": details.get(row.get("batch_no"), {}).get("disposal_reason"),
			"comment": details.get(row.get("batch_no"), {}).get("disposal_comment"),
			"characteristics": _characteristics(row.get("batch_no")),
		}
		for row in held
	]


def _plain_row(item):
	return [
		{
			"item_code": item.item_code,
			"qty": flt(item.actual_qty),
			"uom": item.stock_uom,
		}
	]


@frappe.whitelist()
def stock_rows(warehouse: str, item_code: str | None = None):
	frappe.has_permission("Disposal Act", "write", throw=True)
	items = frappe.db.sql(
		"""select bin.item_code, bin.actual_qty, item.stock_uom, item.has_batch_no
		from `tabBin` bin join `tabItem` item on item.name = bin.item_code
		where bin.warehouse = %(warehouse)s and bin.actual_qty > 0
		and (%(item_code)s is null or bin.item_code = %(item_code)s)
		order by bin.item_code""",
		{"warehouse": warehouse, "item_code": item_code or None},
		as_dict=True,
	)
	return [
		row
		for item in items
		for row in (_batch_rows(item, warehouse) if item.has_batch_no else _plain_row(item))
	]


def _available(row, warehouse):
	if row.batch_no:
		return flt(get_batch_qty(batch_no=row.batch_no, warehouse=warehouse, item_code=row.item_code))
	return flt(frappe.db.get_value("Bin", {"item_code": row.item_code, "warehouse": warehouse}, "actual_qty"))


class DisposalAct(Document):
	def validate(self):
		if not self.items:
			frappe.throw(_("Add the items to dispose of"))
		[self._fill_row(row) for row in self.items]
		self._check_comments()
		self._check_duplicates()
		self.total_rows = len(self.items)
		self.totals = self._totals_text()

	def _fill_row(self, row):
		row.uom = frappe.db.get_value("Item", row.item_code, "stock_uom")
		if self.item_code and row.item_code != self.item_code:
			frappe.throw(_("Row {0}: only {1} is disposed of by this act").format(row.idx, self.item_code))
		if row.batch_no and frappe.db.get_value("Batch", row.batch_no, "item") != row.item_code:
			frappe.throw(_("Row {0}: batch {1} is not of {2}").format(row.idx, row.batch_no, row.item_code))
		if flt(row.qty) <= 0:
			frappe.throw(_("Row {0}: quantity must be positive").format(row.idx))
		if row.batch_no and not row.characteristics:
			row.characteristics = _characteristics(row.batch_no)

	def _check_comments(self):
		needing = {
			row.reason
			for row in self.items
			if row.reason
			and not (row.comment or "").strip()
			and frappe.db.get_value("Disposal Reason", row.reason, "needs_comment")
		}
		if needing:
			frappe.throw(_("Reason {0} needs a comment").format(", ".join(sorted(needing))))

	def _check_duplicates(self):
		keys = [(row.item_code, row.batch_no or "") for row in self.items]
		repeated = sorted({key for key in keys if keys.count(key) > 1})
		if repeated:
			frappe.throw(
				_("Each batch can be listed once: {0}").format(
					", ".join(batch or item for item, batch in repeated)
				)
			)

	def _totals_text(self):
		sums = reduce(
			lambda total, row: {
				**total,
				(row.item_code, row.uom): total.get((row.item_code, row.uom), 0) + flt(row.qty),
			},
			self.items,
			{},
		)
		return "\n".join(f"{item}: {flt(qty, 3)} {uom}" for (item, uom), qty in sums.items())

	def _check_stock(self):
		short = [row for row in self.items if flt(row.qty) > _available(row, self.warehouse) + 1e-9]
		if short:
			frappe.throw(
				_("Not enough stock in {0}: {1}").format(
					self.warehouse, ", ".join(row.batch_no or row.item_code for row in short)
				)
			)

	def on_submit(self):
		self._check_stock()
		entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Issue",
				"purpose": "Material Issue",
				"company": self.company,
				"posting_date": self.posting_date,
				"set_posting_time": 1,
				"remarks": _("Disposal Act {0}").format(self.name),
				"items": [
					{
						"item_code": row.item_code,
						"qty": row.qty,
						"s_warehouse": self.warehouse,
						"batch_no": row.batch_no,
						"use_serial_batch_fields": 1 if row.batch_no else 0,
					}
					for row in self.items
				],
			}
		)
		entry.flags.ignore_permissions = True
		entry.insert()
		entry.submit()
		rates = {(row.item_code, row.batch_no or ""): row.valuation_rate for row in entry.items}
		[row.db_set("valuation_rate", rates.get((row.item_code, row.batch_no or ""))) for row in self.items]
		self.db_set("stock_entry", entry.name)

	def on_cancel(self):
		if self.stock_entry and frappe.db.get_value("Stock Entry", self.stock_entry, "docstatus") == 1:
			entry = frappe.get_doc("Stock Entry", self.stock_entry)
			entry.flags.ignore_permissions = True
			entry.cancel()
