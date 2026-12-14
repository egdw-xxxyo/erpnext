import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, now_datetime

RESULT_FIELDS = {"Passed": "passed", "Repair": "repaired"}


class ProductionShift(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		employee: DF.Link
		employee_name: DF.Data | None
		ended_on: DF.Datetime | None
		passed: DF.Int
		qty_total: DF.Float
		repaired: DF.Int
		started_on: DF.Datetime
		status: DF.Literal["Open", "Closed"]
		units: DF.Int
		workplace: DF.Link

	def validate(self):
		if self.ended_on and get_datetime(self.ended_on) < get_datetime(self.started_on):
			frappe.throw(_("Shift cannot end before it starts"))

	def close(self, ended_on=None):
		self.ended_on = ended_on or now_datetime()
		self.status = "Closed"
		self.update(shift_totals(self.name))
		self.save(ignore_permissions=True)


def shift_totals(shift):
	rows = frappe.get_all(
		"Production Unit Stage",
		filters={"shift": shift, "parenttype": "Production Unit", "finished_on": ("is", "set")},
		fields=["parent", "result", "qty"],
	)
	counts = {
		field: sum(1 for row in rows if row.result == result) for result, field in RESULT_FIELDS.items()
	}
	return {
		"units": len({row.parent for row in rows}),
		"qty_total": sum(flt(row.qty) for row in rows if row.result == "Passed"),
		**counts,
	}
