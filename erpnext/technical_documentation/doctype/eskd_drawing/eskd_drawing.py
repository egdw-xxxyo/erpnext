# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ESKDDrawing(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		doc_designation: DF.Data | None
		doc_kind: DF.Literal[
			"",
			"Part Drawing",
			"Part Electronic Model",
			"Assembly Drawing",
			"Assembly Electronic Model",
			"General Arrangement Drawing",
			"Overall Dimension Drawing",
			"Installation Drawing",
			"Wiring Installation Drawing",
			"Theoretical Drawing",
			"Packaging Drawing",
			"Scheme",
			"Other",
		]
		doc_seq: DF.Int
		file: DF.Attach
		format: DF.Literal["", "A4", "A3", "A2", "A1"]
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		revision: DF.Int
		scheme_code: DF.Data | None
		sheets: DF.Int
		uploaded_by: DF.Link | None
		uploaded_on: DF.Datetime | None
	# end: auto-generated types

	pass
