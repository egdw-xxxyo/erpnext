from frappe.model.document import Document


class FirmwareSourceAsset(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		asset_pattern: DF.Data
		firmware: DF.Link
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		version_regex: DF.Data | None
