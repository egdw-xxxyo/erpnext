from frappe.model.document import Document


class ProcessRouteStage(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		branch: DF.Data | None
		inspection: DF.Literal["", "Manual", "Device"]
		inspection_every: DF.Int
		inspection_template: DF.Link | None
		instructions: DF.SmallText | None
		needs_workstation: DF.Check
		operation: DF.Link
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		stage_name: DF.Data
