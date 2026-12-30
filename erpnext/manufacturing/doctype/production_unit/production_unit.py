import frappe
from frappe import _
from frappe.model.document import Document


class ProductionUnit(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.manufacturing.doctype.production_unit_component.production_unit_component import (
			ProductionUnitComponent,
		)
		from erpnext.manufacturing.doctype.production_unit_nonconformity.production_unit_nonconformity import (
			ProductionUnitNonconformity,
		)
		from erpnext.manufacturing.doctype.production_unit_stage.production_unit_stage import (
			ProductionUnitStage,
		)

		base_item: DF.Link | None
		branch: DF.Data | None
		components: DF.Table[ProductionUnitComponent]
		current_operation: DF.Link | None
		current_stage: DF.Int
		item_code: DF.Link | None
		marked_by: DF.Link | None
		marked_on: DF.Datetime | None
		material_qty: DF.Float
		merged_into: DF.Link | None
		next_stage: DF.Int
		nonconforming: DF.Table[ProductionUnitNonconformity]
		production_line: DF.Link | None
		rewound_from: DF.Link | None
		repair_note: DF.SmallText | None
		route: DF.Link | None
		serial_no: DF.Link | None
		stages: DF.Table[ProductionUnitStage]
		status: DF.Literal[
			"Free",
			"In Work",
			"Under Repair",
			"Scrapped",
			"Ready",
			"Merged",
			"Manufactured",
			"Completed",
		]
		stock_entry: DF.Link | None
		was_repaired: DF.Check
		work_order: DF.Link | None

	def before_save(self):
		unnamed = [row for row in self.components if row.stage_no and not row.stage_name]
		if not (self.route and unnamed):
			return
		names = {row.idx: row.stage_name for row in frappe.get_cached_doc("Process Route", self.route).stages}
		for row in unnamed:
			row.stage_name = names.get(row.stage_no)

	def on_trash(self):
		if self.status != "Free" or self.stages:
			frappe.throw(_("Unit {0} has a production history and cannot be deleted").format(self.name))
