from erpnext.stock.transfer_receipts import repair_all


def execute():
	repaired = repair_all()
	if repaired:
		print(f"repost_missing_transfer_receipts: posted receipt for {', '.join(repaired)}")
