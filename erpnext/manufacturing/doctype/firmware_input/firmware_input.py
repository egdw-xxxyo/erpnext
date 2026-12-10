from frappe.model.document import Document


class FirmwareInput(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		default: DF.Data | None
		description: DF.Data | None
		from_work_order: DF.Check
		identifier: DF.Check
		input_type: DF.Literal["Text", "Number", "Choice"]
		key: DF.Data
		label: DF.Data | None
		max_length: DF.Int
		options: DF.SmallText | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		regex: DF.Data | None
		required: DF.Check
		uppercase: DF.Check
