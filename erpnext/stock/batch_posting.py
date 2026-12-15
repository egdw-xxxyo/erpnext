import frappe


def _batches(doc):
	rows = doc.get("items") or []
	bundles = [row.serial_and_batch_bundle for row in rows if row.get("serial_and_batch_bundle")]
	bundled = frappe.get_all(
		"Serial and Batch Entry", filters={"parent": ("in", bundles or [""])}, pluck="batch_no"
	)
	return sorted({row.batch_no for row in rows if row.get("batch_no")} | {name for name in bundled if name})


def sync(doc, method=None):
	batches = _batches(doc)
	if not batches:
		return
	if doc.docstatus == 1:
		frappe.db.sql(
			"update `tabBatch` set awaiting_posting = 0 where awaiting_posting = 1 and name in %(batches)s",
			{"batches": batches},
		)
		return
	frappe.db.sql(
		"""update `tabBatch` b set b.awaiting_posting = 1
		where b.name in %(batches)s and not exists (
			select 1 from `tabSerial and Batch Entry` e
			join `tabSerial and Batch Bundle` sbb on sbb.name = e.parent
			where e.batch_no = b.name and sbb.docstatus = 1 and sbb.is_cancelled = 0
			and sbb.voucher_no != %(voucher)s
		)""",
		{"batches": batches, "voucher": doc.name},
	)
