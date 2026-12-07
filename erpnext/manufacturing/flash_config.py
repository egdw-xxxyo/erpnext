"""Flashing configuration of a `Firmware`: a JSON document plus its input fields.

The config says which chip family the image is for and which extra records (serial number,
hardware revision, calibration ...) are written beside the firmware, each one built from the
values the operator typed. It is plain data, so a preset shipped as a file in `flash_presets/`
can be loaded into any firmware and tuned there.

    {
      "target":  {"family_id": "0xE48BFF56", "flash_base": "0x10000000", "flash_size": "0x200000"},
      "writes":  [{"name": "Serial record", "from_end": "0x1000", "magic": "TTSN",
                   "fields": [{"encoding": "ascii", "value": "{serial}", "terminator": "nul"}]}],
      "verify":  {"mode": "Console", "pattern": "SN {serial}", "baud": 115200, "timeout": 20},
      "instructions": "<ol>...</ol>"
    }

A write lands at `offset` from the flash base, or `from_end` bytes before the end of flash.
`value` is a template: `{key}` is replaced by the input with that key. Encodings: `ascii`
(`size` pads to a fixed width with `pad`, else a NUL `terminator` is added unless it is
`"none"`), `uint8`/`uint16`/`uint32` (`endian` little by default) and `hex`.
"""

import json
import re
from pathlib import Path

import frappe
from frappe import _

PRESET_DIR = Path(__file__).parent / "flash_presets"
PLACEHOLDER = re.compile(r"\{(\w+)\}")
INT_SIZES = {"uint8": 1, "uint16": 2, "uint32": 4}
ENCODINGS = ("ascii", "hex", *INT_SIZES)
MAX_RECORD = 4096
KEY = re.compile(r"[a-z][a-z0-9_]*")
RESERVED_KEYS = {"firmware", "version"}


# --- presets -------------------------------------------------------------------------------


def list_presets():
	presets = []
	for path in sorted(PRESET_DIR.glob("*.json")):
		data = json.loads(path.read_text(encoding="utf-8"))
		presets.append({"name": path.stem, "title": data.get("title") or path.stem})
	return presets


def load_preset(name):
	if not re.fullmatch(r"[a-z0-9_]+", name or ""):
		frappe.throw(_("Unknown preset {0}").format(frappe.bold(name)))
	path = PRESET_DIR / f"{name}.json"
	if not path.exists():
		frappe.throw(_("Unknown preset {0}").format(frappe.bold(name)))
	return json.loads(path.read_text(encoding="utf-8"))


# --- parsing -------------------------------------------------------------------------------


def _number(value, label):
	try:
		return int(str(value).strip(), 0)
	except ValueError:
		frappe.throw(_("{0} must be a number, got {1}").format(label, frappe.bold(value)))


def placeholders(template):
	return set(PLACEHOLDER.findall(template or ""))


def parse(text):
	"""Validate the JSON and return it with numbers parsed; throws a readable error."""
	try:
		raw = json.loads(text) if isinstance(text, str) else dict(text or {})
	except ValueError as e:
		frappe.throw(_("Flash configuration is not valid JSON: {0}").format(e))
	if not isinstance(raw, dict):
		frappe.throw(_("Flash configuration must be a JSON object"))

	target = raw.get("target") or {}
	family_id = _number(target.get("family_id"), _("target.family_id"))
	flash_base = _number(target.get("flash_base", 0), _("target.flash_base"))
	flash_size = _number(target["flash_size"], _("target.flash_size")) if target.get("flash_size") else None

	writes = []
	for index, write in enumerate(raw.get("writes") or [], 1):
		label = _("Write {0}").format(index)
		if "offset" in write:
			address = flash_base + _number(write["offset"], f"{label}: offset")
		elif "from_end" in write:
			if not flash_size:
				frappe.throw(_("{0}: from_end needs target.flash_size").format(label))
			address = flash_base + flash_size - _number(write["from_end"], f"{label}: from_end")
		else:
			frappe.throw(_("{0}: give offset or from_end").format(label))

		fields = write.get("fields") or []
		for field in fields:
			if field.get("encoding") not in ENCODINGS:
				frappe.throw(
					_("{0}: encoding must be one of {1}").format(label, ", ".join(ENCODINGS))
				)
			if not field.get("value"):
				frappe.throw(_("{0}: every field needs a value template").format(label))
		writes.append(
			{
				"name": write.get("name") or label,
				"address": address,
				"magic": (write.get("magic") or "").encode("ascii"),
				"fields": fields,
			}
		)

	verify = raw.get("verify") or {}
	if verify.get("mode", "Operator") not in ("Console", "Operator"):
		frappe.throw(_("verify.mode must be Console or Operator"))
	if verify.get("mode") == "Console" and not verify.get("pattern"):
		frappe.throw(_("verify.pattern is required for console verification"))

	return {
		"family_id": family_id,
		"flash_base": flash_base,
		"flash_size": flash_size,
		"writes": writes,
		"verify": verify,
		"instructions": raw.get("instructions") or "",
	}


def used_keys(config):
	"""Input keys the config refers to, for checking them against the firmware's inputs."""
	keys = set()
	for write in config["writes"]:
		for field in write["fields"]:
			keys |= placeholders(field["value"])
	keys |= placeholders(config["verify"].get("pattern"))
	return keys


def lowest_address(config):
	"""Where the first extra record starts: the firmware image must stay below it."""
	return min((write["address"] for write in config["writes"]), default=None)


# --- inputs --------------------------------------------------------------------------------


def firmware_inputs(firmware):
	return frappe.get_all(
		"Firmware Input",
		filters={"parent": firmware, "parenttype": "Firmware"},
		fields=[
			"key",
			"label",
			"input_type",
			"required",
			"default",
			"options",
			"regex",
			"max_length",
			"uppercase",
			"identifier",
			"from_work_order",
			"description",
		],
		order_by="idx",
	)


def check_input_rows(rows):
	seen = set()
	for row in rows:
		if not KEY.fullmatch(row.key or ""):
			frappe.throw(
				_("Input key {0} must be lowercase letters, digits and _, starting with a letter").format(
					frappe.bold(row.key)
				)
			)
		if row.key in RESERVED_KEYS:
			frappe.throw(_("Input key {0} is reserved").format(frappe.bold(row.key)))
		if row.key in seen:
			frappe.throw(_("Input key {0} is used twice").format(frappe.bold(row.key)))
		seen.add(row.key)
		if row.regex:
			try:
				re.compile(row.regex)
			except re.error as e:
				frappe.throw(_("Input {0}: invalid regex: {1}").format(frappe.bold(row.key), e))
	return seen


def validate_values(rows, supplied):
	"""Apply defaults and the rules of every input; returns `{key: text}` ready for the templates."""
	supplied = supplied or {}
	values = {}
	for row in rows:
		label = row.label or row.key
		value = str(supplied.get(row.key) if supplied.get(row.key) is not None else "").strip()
		if not value:
			value = (row.default or "").strip()
		if not value:
			if row.required:
				frappe.throw(_("{0} is required").format(frappe.bold(label)))
			continue
		if row.uppercase:
			value = value.upper()
		if row.max_length and len(value) > row.max_length:
			frappe.throw(_("{0}: at most {1} characters").format(frappe.bold(label), row.max_length))
		if row.regex and not re.fullmatch(row.regex, value):
			frappe.throw(_("{0}: {1} has characters that cannot be written").format(frappe.bold(label), value))
		if row.input_type == "Number":
			value = str(_number(value, label))
		elif row.input_type == "Choice":
			choices = [line.strip() for line in (row.options or "").splitlines() if line.strip()]
			if value not in choices:
				frappe.throw(_("{0}: choose one of {1}").format(frappe.bold(label), ", ".join(choices)))
		values[row.key] = value
	return values


def identifier(rows, values):
	"""The value that names the board on screen and in the file name."""
	for row in rows:
		if row.identifier and values.get(row.key):
			return values[row.key]
	return None


# --- encoding ------------------------------------------------------------------------------


def render(template, values):
	def replace(match):
		key = match.group(1)
		if key not in values:
			frappe.throw(_("Input {0} has no value").format(frappe.bold(key)))
		return values[key]

	return PLACEHOLDER.sub(replace, template)


def render_optional(template, values):
	"""Like `render`, but None when an input the template needs is empty."""
	if not template or not placeholders(template) <= set(values):
		return None
	return render(template, values)


def _encode(field, values):
	text = render(field["value"], values)
	encoding = field["encoding"]
	if encoding == "ascii":
		try:
			data = text.encode("ascii")
		except UnicodeEncodeError:
			frappe.throw(_("{0} contains characters outside ASCII").format(frappe.bold(text)))
		size = field.get("size")
		if size:
			if len(data) > size:
				frappe.throw(_("{0} is longer than {1} bytes").format(frappe.bold(text), size))
			return data.ljust(size, bytes([_number(field.get("pad", 0), "pad")]))
		return data if field.get("terminator") == "none" else data + b"\0"
	if encoding == "hex":
		try:
			return bytes.fromhex(text)
		except ValueError:
			frappe.throw(_("{0} is not a hex string").format(frappe.bold(text)))
	number = _number(text, field["value"])
	try:
		return number.to_bytes(INT_SIZES[encoding], field.get("endian", "little"))
	except OverflowError:
		frappe.throw(_("{0} does not fit {1}").format(frappe.bold(text), encoding))


def build_writes(config, values):
	"""`[(address, bytes)]`: every record the config describes, filled from `values`."""
	writes = []
	for write in config["writes"]:
		data = write["magic"] + b"".join(_encode(field, values) for field in write["fields"])
		if len(data) > MAX_RECORD:
			frappe.throw(_("{0} is longer than {1} bytes").format(write["name"], MAX_RECORD))
		writes.append((write["address"], data))
	return writes
