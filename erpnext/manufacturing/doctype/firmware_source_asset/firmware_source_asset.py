from frappe.model.document import Document


class FirmwareSourceAsset(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		app: DF.Data | None
		asset_pattern: DF.Data
		firmware: DF.Link | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		target_type: DF.Literal["Firmware", "Mobile App"]
		version_regex: DF.Data | None
