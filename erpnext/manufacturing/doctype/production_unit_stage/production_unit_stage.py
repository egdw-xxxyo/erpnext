from frappe.model.document import Document


class ProductionUnitStage(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		attempt: DF.Int
		checklist: DF.Link | None
		checklist_ticks: DF.JSON | None
		employee: DF.Link | None
		employee_name: DF.Data | None
		finished_on: DF.Datetime | None
		inspection_required: DF.Check
		operation: DF.Link | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		qty: DF.Float
		measurement_source: DF.Literal["", "Manual", "Scanner", "Device", "App"]
		quality_inspection: DF.Link | None
		reason: DF.SmallText | None
		result: DF.Literal["", "Passed", "Repair", "Cancelled"]
		shift: DF.Link | None
		stage_name: DF.Data | None
		stage_no: DF.Int
		started_by: DF.Link | None
		started_by_name: DF.Data | None
		started_on: DF.Datetime | None
		workplace: DF.Link | None
		workstation: DF.Link | None
