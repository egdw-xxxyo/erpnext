from frappe.model.document import Document


class ProductionUnitComponent(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		added_on: DF.Datetime | None
		batch_no: DF.Link | None
		from_rejected: DF.Check
		item_code: DF.Link
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		qty: DF.Float
		returned: DF.Check
		returned_to: DF.Link | None
		rewound_from: DF.Link | None
		serial_no: DF.Link | None
		source_warehouse: DF.Link | None
		stage_name: DF.Data | None
		stage_no: DF.Int
		uom: DF.Link | None
		warehouse: DF.Link | None
