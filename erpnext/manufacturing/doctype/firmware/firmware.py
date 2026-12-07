import frappe
from frappe import _
from frappe.model.document import Document

from erpnext.manufacturing import flash_config


class Firmware(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.manufacturing.doctype.firmware_attribute.firmware_attribute import FirmwareAttribute
		from erpnext.manufacturing.doctype.firmware_input.firmware_input import FirmwareInput

		description: DF.SmallText | None
		disabled: DF.Check
		firmware_name: DF.Data
		flash_config: DF.Code | None
		inputs: DF.Table[FirmwareInput]
		latest_version: DF.Link | None
		attributes: DF.Table[FirmwareAttribute]

	def validate(self):
		keys = flash_config.check_input_rows(self.inputs)
		self.check_attributes(keys)
		if not (self.flash_config or "").strip():
			return
		config = flash_config.parse(self.flash_config)
		unknown = flash_config.used_keys(config) - keys
		if unknown:
			frappe.throw(
				_("The flash configuration uses inputs that do not exist: {0}").format(
					frappe.bold(", ".join(sorted(unknown)))
				)
			)

	def check_attributes(self, keys):
		for row in self.attributes:
			unknown = flash_config.placeholders(row.value) - keys - flash_config.RESERVED_KEYS
			if unknown:
				frappe.throw(
					_("Row {0}: the value uses inputs that do not exist: {1}").format(
						row.idx, frappe.bold(", ".join(sorted(unknown)))
					)
				)
			# A mapping to an attribute that was never created is a one-line job, not an error.
			if row.attribute and not frappe.db.exists("Additional Attribute", row.attribute):
				frappe.get_doc({"doctype": "Additional Attribute", "attribute_name": row.attribute}).insert(
					ignore_permissions=True
				)

	def config(self):
		"""The parsed flash configuration; throws when none is set."""
		if not (self.flash_config or "").strip():
			frappe.throw(_("Firmware {0} has no flash configuration").format(frappe.bold(self.name)))
		return flash_config.parse(self.flash_config)

	def refresh_latest_version(self):
		"""Newest Released version, or none when every version is a draft or withdrawn."""
		self.latest_version = latest_released(self.name)


def latest_released(firmware):
	return frappe.db.get_value(
		"Firmware Version",
		{"firmware": firmware, "status": "Released"},
		"name",
		order_by="released_on desc, creation desc",
	)


def update_latest_version(firmware):
	frappe.db.set_value(
		"Firmware", firmware, "latest_version", latest_released(firmware), update_modified=False
	)


@frappe.whitelist()
def get_presets():
	frappe.only_for(("System Manager", "Manufacturing Manager", "Manufacturing User"))
	return flash_config.list_presets()


@frappe.whitelist()
def get_preset(name):
	"""A preset's configuration and its input rows, ready to drop into a Firmware form."""
	frappe.only_for(("System Manager", "Manufacturing Manager"))
	preset = flash_config.load_preset(name)
	inputs = preset.pop("inputs", [])
	preset.pop("title", None)
	attributes = preset.pop("attributes", [])
	import json

	return {
		"flash_config": json.dumps(preset, indent=1, ensure_ascii=False),
		"inputs": inputs,
		"attributes": attributes,
	}


@frappe.whitelist()
def preview_writes(firmware, values=None):
	"""What the configuration would write for these input values, as hex, to test a mapping."""
	frappe.only_for(("System Manager", "Manufacturing Manager"))
	import json

	doc = frappe.get_doc("Firmware", firmware)
	config = doc.config()
	filled = flash_config.validate_values(doc.inputs, json.loads(values) if isinstance(values, str) else values)
	return [
		{"address": f"0x{address:08X}", "length": len(data), "hex": data.hex(" ").upper()}
		for address, data in flash_config.build_writes(config, filled)
	]
