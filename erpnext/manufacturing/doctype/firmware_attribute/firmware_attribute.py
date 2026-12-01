from frappe.model.document import Document


class FirmwareAttribute(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		apply_to: DF.Literal["Serial No and Item", "Serial No", "Item"]
		attribute: DF.Link
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		value: DF.Data
