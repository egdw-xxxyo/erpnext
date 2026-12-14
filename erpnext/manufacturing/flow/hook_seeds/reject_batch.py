from erpnext.manufacturing.flow import batch_qc

HOOK = {
	"label": "Перемістити забраковану партію на склад браку",
	"events": ["Measured"],
	"tracks": "Batch",
	"params": [
		{
			"fieldname": "reject_warehouse",
			"label": "Reject Warehouse",
			"fieldtype": "Link",
			"options": "Warehouse",
			"reqd": 1,
			"link_filters": {"is_group": 0},
		}
	],
	"description": "Після заміру партії, якщо замір не пройшов, переміщує партію зі складу, де вона "
	"лежить, на склад браку. Повернення з браку поверне її туди ж.",
}


def run(e):
	if e.inspection.status == "Accepted":
		return None
	return batch_qc.reject(e.batch.name, e.params.reject_warehouse)
