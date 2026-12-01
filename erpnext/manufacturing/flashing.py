"""Firmware flashing as a step of the production route.

A BOM operation names the `Firmware` the unit receives there. The Job Card of that operation
carries the frozen `Firmware Version`, and the bench works the cards like any other operation:
take the next open card, flash its firmware and a board serial onto the board, close the card.
The board serial is not the ERP serial (the firmware reads at most 12 characters): it is minted
from the prefix of the item's `Serial Number Template` plus a 6-digit counter and stored next to
the ERP serial on the `Serial No`, so either number finds the other. The label carries the board
serial, the one the board shows. On close the firmware version is stored on the unit as the
«Прошивка» attribute of its `Serial No`.

The board is reached by the browser (see the `firmware-flashing` page); this module only builds
the image, keeps the audit trail (`Flash Attempt`) and closes the card.
"""

import json
import re

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import now_datetime

from erpnext.manufacturing import flash_config, uf2
from erpnext.manufacturing.doctype.firmware.firmware import latest_released
from erpnext.manufacturing.doctype.firmware_version.firmware_version import read_image_file
from erpnext.stock.additional_attributes import ROW_DOCTYPE, copy_attribute_rows_to

FREE_STATUS = "Open"
CLAIMED_STATUS = "Work In Progress"
LIVE_WORK_ORDER_STATUSES = ("Not Started", "In Process")
ROLES = ("Manufacturing User", "Manufacturing Manager", "System Manager")


# --- Job Card stamping ---------------------------------------------------------------------


def bom_firmware(bom_no, operation, sequence_id=None):
	"""The firmware a BOM operation flashes, if it is a flashing step."""
	return (bom_flash_step(bom_no, operation, sequence_id) or {}).get("firmware")


def bom_flash_step(bom_no, operation, sequence_id=None):
	"""The firmware and pinned version of a BOM operation, if it is a flashing step."""
	if not bom_no or not operation:
		return None
	filters = {"parent": bom_no, "parenttype": "BOM", "operation": operation}
	fields = ["firmware", "firmware_version"]
	if sequence_id:
		exact = frappe.db.get_value(
			"BOM Operation", {**filters, "sequence_id": sequence_id}, fields, as_dict=True
		)
		if exact and exact.firmware:
			return exact
	row = frappe.db.get_value("BOM Operation", filters, fields, as_dict=True)
	return row if row and row.firmware else None


def stamp_job_card(doc, method=None):
	"""`Job Card.before_insert`: freeze the firmware version this card will flash.

	Later releases do not change a card that already exists; withdrawing the frozen version
	does (see `_usable_version`).
	"""
	step = bom_flash_step(doc.bom_no, doc.operation, doc.get("sequence_id")) or {}
	if doc.get("firmware"):
		firmware = doc.firmware
	else:
		firmware = step.get("firmware")
		if not firmware:
			return
		doc.firmware = firmware

	if not doc.get("firmware_version"):
		pinned = step.get("firmware_version")
		if pinned and frappe.db.get_value("Firmware Version", pinned, "status") == "Released":
			doc.firmware_version = pinned
		else:
			doc.firmware_version = latest_released(firmware)


def validate_bom_firmware(doc, method=None):
	"""`BOM.validate`: a firmware on an operation has to be usable."""
	for row in doc.get("operations") or []:
		firmware = row.get("firmware")
		if not firmware:
			continue
		if frappe.db.get_value("Firmware", firmware, "disabled"):
			frappe.throw(_("Row {0}: firmware {1} is disabled").format(row.idx, frappe.bold(firmware)))
		version = row.get("firmware_version")
		if not version:
			continue
		owner, status = frappe.db.get_value("Firmware Version", version, ["firmware", "status"]) or (
			None,
			None,
		)
		if owner != firmware:
			frappe.throw(
				_("Row {0}: version {1} does not belong to firmware {2}").format(
					row.idx, frappe.bold(version), frappe.bold(firmware)
				)
			)
		if status != "Released":
			frappe.throw(_("Row {0}: version {1} is not released").format(row.idx, frappe.bold(version)))


# --- helpers -------------------------------------------------------------------------------


def _check_roles():
	frappe.only_for(ROLES)


def _employee():
	from erpnext.devices.otdr_measurement_api import _session_employee

	return _session_employee()


def _assert_workplace(workplace):
	if not workplace:
		return
	from erpnext.devices.otdr_measurement_api import _assert_workplace_allowed

	_assert_workplace_allowed(workplace, _employee())


def _first_serial(value):
	return (value or "").splitlines()[0].strip() if value else None


def _setup(firmware):
	"""The enabled Firmware with its parsed flash configuration."""
	doc = frappe.get_doc("Firmware", firmware)
	if doc.disabled:
		frappe.throw(_("Firmware {0} is disabled").format(frappe.bold(firmware)))
	return doc, doc.config()


def _start_attempt(
	doc, config, version, values, workplace, job_card=None, serial_no=None, keep_params=False
):
	"""Open a Flash Attempt after proving the values can be turned into records."""
	if not keep_params:
		flash_config.build_writes(config, values)
	attempt = frappe.get_doc(
		{
			"doctype": "Flash Attempt",
			"job_card": job_card,
			"serial_no": serial_no,
			"board_serial": flash_config.identifier(doc.inputs, values),
			"status": "In Progress",
			"workplace": workplace,
			"employee": _employee(),
			"firmware": doc.name,
			"firmware_version": version,
			"input_values": json.dumps(values, ensure_ascii=False),
			"keep_params": 1 if keep_params else 0,
			"image_sha256": frappe.db.get_value("Firmware Version", version, "sha256"),
			"started_on": now_datetime(),
		}
	).insert(ignore_permissions=True)
	return attempt


def _usable_version(card):
	"""The card's version, replaced by the newest release when the frozen one was withdrawn."""
	version = card.firmware_version
	if version and frappe.db.get_value("Firmware Version", version, "status") == "Released":
		return version

	version = latest_released(card.firmware)
	if not version:
		frappe.throw(
			_("Firmware {0} has no released version. Release one before flashing {1}").format(
				frappe.bold(card.firmware), card.name
			)
		)
	frappe.db.set_value("Job Card", card.name, "firmware_version", version, update_modified=False)
	return version


def _workstations(workplace):
	if not workplace:
		return []
	return [
		row.workstation
		for row in frappe.get_all(
			"Workplace Operation",
			filters={"parent": workplace, "parenttype": "Workplace"},
			fields=["workstation"],
		)
		if row.workstation
	]


def _free_cards(workplace=None, item_code=None, limit=50):
	filters = {
		"docstatus": 0,
		"status": FREE_STATUS,
		"firmware": ["is", "set"],
		"serial_no": ["is", "set"],
	}
	if item_code:
		filters["production_item"] = item_code
	workstations = _workstations(workplace)
	if workstations:
		filters["workstation"] = ["in", workstations]

	cards = frappe.get_all(
		"Job Card",
		filters=filters,
		fields=["name", "serial_no", "production_item", "firmware", "firmware_version", "work_order"],
		order_by="creation asc",
		limit=limit,
	)
	return [
		card
		for card in cards
		if frappe.db.get_value("Work Order", card.work_order, "status") in LIVE_WORK_ORDER_STATUSES
	]


def _payload(attempt):
	"""What the page needs to show the operator and to flash the board."""
	config = frappe.get_doc("Firmware", attempt.firmware).config()
	values = json.loads(attempt.input_values or "{}")
	version = frappe.db.get_value(
		"Firmware Version",
		attempt.firmware_version,
		["version", "sha256", "image_size", "release_notes"],
		as_dict=True,
	)
	card = (
		frappe.db.get_value(
			"Job Card", attempt.job_card, ["production_item", "item_name", "work_order"], as_dict=True
		)
		if attempt.job_card
		else frappe._dict()
	)
	board = attempt.board_serial or attempt.serial_no
	pattern = flash_config.render_optional(config["verify"].get("pattern"), values)
	return {
		"attempt": attempt.name,
		"simple": not attempt.job_card,
		"job_card": attempt.job_card,
		"work_order": card.get("work_order"),
		"serial_no": attempt.serial_no,
		"board_serial": board,
		"item_code": card.get("production_item"),
		"item_name": card.get("item_name"),
		"firmware": attempt.firmware,
		"firmware_version": attempt.firmware_version,
		"version": version.version,
		"sha256": version.sha256,
		"image_size": version.image_size,
		"release_notes": version.release_notes,
		"file_name": f"{board or re.sub(r'[^A-Za-z0-9._-]+', '_', version.version)}.uf2",
		"inputs": values,
		"instructions": config["instructions"],
		"verify_mode": config["verify"].get("mode", "Operator") if pattern else "Operator",
		"verify_baud": config["verify"].get("baud", 115200),
		"verify_timeout": config["verify"].get("timeout", 20),
		"verify_pattern": pattern or "",
	}


def _own_attempt(name, statuses=("In Progress",)):
	attempt = frappe.get_doc("Flash Attempt", name)
	if statuses and attempt.status not in statuses:
		frappe.throw(_("Flash attempt {0} is {1}").format(name, _(attempt.status)))
	if attempt.owner != frappe.session.user and "Manufacturing Manager" not in frappe.get_roles():
		frappe.throw(_("Flash attempt {0} belongs to another operator").format(name), frappe.PermissionError)
	return attempt


def board_serial_for(serial_no, item_code):
	"""The number written into the board for this unit: template prefix + 6-digit counter.

	Minted once and kept on the `Serial No`, so a retry or a reflash of the same unit gets the
	same number and an abandoned attempt wastes nothing.
	"""
	existing = frappe.db.get_value("Serial No", serial_no, "board_serial")
	if existing:
		return existing

	template = frappe.db.get_value("Item", item_code, "serial_number_template")
	prefix = template and frappe.db.get_value("Serial Number Template", template, "board_serial_prefix")
	if not prefix:
		frappe.throw(
			_("Serial number template of {0} has no board serial prefix").format(frappe.bold(item_code))
		)
	if not re.fullmatch(r"[A-Z0-9]{6}", prefix):
		frappe.throw(_("Board serial prefix {0} must be 6 characters A-Z or 0-9").format(frappe.bold(prefix)))

	board_serial = make_autoname(f"{prefix}.######")
	if len(board_serial) != 12:
		frappe.throw(_("Board serial numbers with prefix {0} are used up").format(frappe.bold(prefix)))

	frappe.db.set_value("Serial No", serial_no, "board_serial", board_serial, update_modified=False)
	return board_serial


# --- endpoints -----------------------------------------------------------------------------


def _flashable_firmwares():
	"""Enabled firmwares with their released versions, newest first, for flashing without a work order."""
	versions = frappe.get_all(
		"Firmware Version",
		filters={"status": "Released"},
		fields=["name", "firmware", "version", "released_on", "source_status"],
		order_by="released_on desc, creation desc",
	)
	by_firmware = {}
	for row in versions:
		by_firmware.setdefault(row.firmware, []).append(
			{
				"name": row.name,
				"version": row.version,
				"released_on": str(row.released_on or ""),
				"source_status": row.source_status or "",
			}
		)
	return [
		{
			"firmware": name,
			"versions": by_firmware[name],
			"inputs": flash_config.firmware_inputs(name),
		}
		for name in frappe.get_all(
			"Firmware", filters={"disabled": 0, "flash_config": ["is", "set"]}, pluck="name", order_by="name"
		)
		if name in by_firmware
	]


@frappe.whitelist(methods=["GET", "POST"])
def get_overview(workplace=None):
	"""Boards waiting per firmware, the operator's open attempt and the latest attempts."""
	_check_roles()
	_assert_workplace(workplace)

	waiting = {}
	for card in _free_cards(workplace, limit=500):
		row = waiting.setdefault(
			(card.production_item, card.firmware),
			{
				"item_code": card.production_item,
				"firmware": card.firmware,
				"version": latest_released(card.firmware),
				"count": 0,
			},
		)
		row["count"] += 1

	open_attempt = frappe.db.get_value(
		"Flash Attempt", {"status": "In Progress", "owner": frappe.session.user}, "name"
	)
	recent = frappe.get_all(
		"Flash Attempt",
		fields=[
			"name",
			"serial_no",
			"board_serial",
			"job_card",
			"status",
			"firmware_version",
			"verified_by",
			"finished_on",
			"owner",
		],
		order_by="modified desc",
		limit=15,
	)
	return {
		"firmwares": _flashable_firmwares(),
		"waiting": list(waiting.values()),
		"open_attempt": _payload(frappe.get_doc("Flash Attempt", open_attempt)) if open_attempt else None,
		"recent": recent,
	}


@frappe.whitelist(methods=["POST"])
def next_board(workplace=None, item_code=None):
	"""Hand the operator the next board to flash, claiming its Job Card.

	An attempt this operator left open comes back first, so a reloaded page picks up where it
	stopped instead of burning a second serial.
	"""
	_check_roles()
	_assert_workplace(workplace)

	open_attempt = frappe.db.get_value(
		"Flash Attempt", {"status": "In Progress", "owner": frappe.session.user}, "name"
	)
	if open_attempt:
		return {**_payload(frappe.get_doc("Flash Attempt", open_attempt)), "resumed": True}

	for candidate in _free_cards(workplace, item_code, limit=20):
		card = frappe.get_doc("Job Card", candidate.name)
		# Another bench may have taken it between the list and now.
		if (
			frappe.db.get_value("Job Card", card.name, "status", for_update=True) != FREE_STATUS
			or card.docstatus != 0
		):
			continue

		serial = _first_serial(card.serial_no)
		if frappe.db.get_value("Firmware", card.firmware, "disabled"):
			continue
		firmware, config = _setup(card.firmware)
		version = _usable_version(card)

		values = {}
		for row in firmware.inputs:
			if row.from_work_order:
				values[row.key] = board_serial_for(serial, card.production_item)
		values = flash_config.validate_values(firmware.inputs, values)

		attempt = _start_attempt(
			firmware, config, version, values, workplace, job_card=card.name, serial_no=serial
		)
		frappe.db.set_value(
			"Job Card", card.name, {"status": CLAIMED_STATUS, "actual_start_date": now_datetime()}
		)
		frappe.db.commit()
		return {
			**_payload(attempt),
			"resumed": False,
			"remaining": len(_free_cards(workplace, item_code, 500)),
		}

	frappe.throw(_("No board is waiting for flashing at this workplace"))


@frappe.whitelist(methods=["POST"])
def start_simple(firmware, firmware_version=None, inputs=None, workplace=None, override=1):
	"""Flash a chosen firmware without a work order or Job Card.

	`inputs` are the values of the firmware's input fields. A firmware with no serial input, or
	one left empty, goes on alone and the board keeps whatever it already has. Nothing is recorded
	on a `Serial No`. With `override` off only the firmware is written: the inputs are ignored and
	the board keeps its serial and every other parameter.
	"""
	_check_roles()
	_assert_workplace(workplace)

	open_attempt = frappe.db.get_value(
		"Flash Attempt", {"status": "In Progress", "owner": frappe.session.user}, "name"
	)
	if open_attempt:
		return {**_payload(frappe.get_doc("Flash Attempt", open_attempt)), "resumed": True}

	doc, config = _setup(firmware)
	version = firmware_version or latest_released(firmware)
	if not version or frappe.db.get_value(
		"Firmware Version", version, ["firmware", "status"], as_dict=True
	) != frappe._dict(firmware=firmware, status="Released"):
		frappe.throw(_("Choose a released version of {0}").format(frappe.bold(firmware)))

	keep_params = not frappe.utils.cint(override)
	if keep_params:
		values = {}
	else:
		supplied = json.loads(inputs) if isinstance(inputs, str) and inputs else (inputs or {})
		values = flash_config.validate_values(doc.inputs, supplied)

	attempt = _start_attempt(doc, config, version, values, workplace, keep_params=keep_params)
	frappe.db.commit()
	return {**_payload(attempt), "resumed": False}


@frappe.whitelist(methods=["GET"])
def get_image(attempt):
	"""The UF2 for this board: the frozen firmware version plus the serial record."""
	_check_roles()
	attempt = _own_attempt(attempt)
	config = frappe.get_doc("Firmware", attempt.firmware).config()
	file_url = frappe.db.get_value("Firmware Version", attempt.firmware_version, "file")
	data = read_image_file(file_url)

	if uf2.sha256(data) != attempt.image_sha256:
		frappe.throw(_("Firmware file of {0} changed after release").format(attempt.firmware_version))

	writes = (
		[]
		if attempt.keep_params
		else flash_config.build_writes(config, json.loads(attempt.input_values or "{}"))
	)
	board = attempt.board_serial or attempt.serial_no
	image = uf2.build_image(data, writes, config["family_id"])
	frappe.response["type"] = "download"
	frappe.response["filename"] = f"{board or attempt.firmware_version}.uf2"
	frappe.response["filecontent"] = image


@frappe.whitelist(methods=["POST"])
def confirm(attempt, console_line=None, verified_by="Operator"):
	"""The board is flashed: record how it was checked and close the Job Card."""
	_check_roles()
	attempt = _own_attempt(attempt)
	config = frappe.get_doc("Firmware", attempt.firmware).config()

	if verified_by == "Console":
		expected = flash_config.render_optional(
			config["verify"].get("pattern"), json.loads(attempt.input_values or "{}")
		)
		if not expected:
			frappe.throw(_("This flash has nothing to read back from the console"))
		if not console_line or expected not in console_line:
			frappe.throw(
				_("The board did not report {0}. It said: {1}").format(
					frappe.bold(expected), frappe.bold(console_line or "-")
				)
			)
	elif verified_by not in ("Operator", "USB"):
		frappe.throw(_("Unknown verification {0}").format(verified_by))

	if attempt.job_card:
		card = frappe.get_doc("Job Card", attempt.job_card)
		if card.docstatus == 0:
			from erpnext.manufacturing.doctype.production_line.production_line import _complete_job_card

			_complete_job_card(card)
		record_attributes(attempt)

	attempt.db_set(
		{
			"status": "Done",
			"finished_on": now_datetime(),
			"verified_by": verified_by,
			"console_line": (console_line or "")[:500],
		}
	)
	frappe.db.commit()
	return {
		"serial_no": attempt.serial_no,
		"job_card": attempt.job_card,
		"firmware_version": attempt.firmware_version,
	}


@frappe.whitelist(methods=["POST"])
def fail(attempt, reason=None):
	"""The board did not take the firmware: log it and put the card back for another try."""
	_check_roles()
	return _give_back(attempt, "Failed", reason)


@frappe.whitelist(methods=["POST"])
def release(attempt):
	"""The operator walked away from the board: return its card to the pool."""
	_check_roles()
	return _give_back(attempt, "Released")


LOG_ATTEMPTS_KEPT = 100
LOG_MAX_CHARS = 200_000


@frappe.whitelist(methods=["POST"])
def save_log(attempt, log=None):
	"""Append the browser's flashing log to the attempt; only the newest attempts keep theirs."""
	_check_roles()
	attempt = _own_attempt(attempt, statuses=())
	text = ((attempt.client_log + "\n\n") if attempt.client_log else "") + (log or "")
	attempt.db_set("client_log", text[-LOG_MAX_CHARS:], update_modified=False)
	_trim_logs()
	frappe.db.commit()


def _trim_logs():
	old = frappe.get_all(
		"Flash Attempt",
		filters={"client_log": ["is", "set"]},
		order_by="creation desc",
		limit_start=LOG_ATTEMPTS_KEPT,
		limit_page_length=1000,
		pluck="name",
	)
	for name in old:
		frappe.db.set_value("Flash Attempt", name, "client_log", None, update_modified=False)


def _give_back(attempt, status, reason=None):
	attempt = _own_attempt(attempt)
	if attempt.job_card:
		frappe.db.set_value("Job Card", attempt.job_card, {"status": FREE_STATUS, "actual_start_date": None})
	attempt.db_set({"status": status, "finished_on": now_datetime(), "failure_reason": (reason or "")[:500]})
	frappe.db.commit()
	return {"attempt": attempt.name, "status": status}


# --- the unit remembers its firmware -------------------------------------------------------


def record_attributes(attempt):
	"""Write the firmware's attribute mapping onto the unit.

	Each row of the firmware's «Attributes» turns the flashed version and the typed inputs
	into the value of one `Additional Attribute`, replacing an older value on a reflash. A
	template that comes out empty (an optional input left blank) leaves that attribute alone.
	"""
	if not attempt.serial_no:
		return
	firmware = frappe.get_doc("Firmware", attempt.firmware)
	context = {
		**json.loads(attempt.input_values or "{}"),
		"firmware": attempt.firmware,
		"version": frappe.db.get_value("Firmware Version", attempt.firmware_version, "version"),
	}

	targets = {"Serial No": [attempt.serial_no]}
	item_code = frappe.db.get_value("Serial No", attempt.serial_no, "item_code")
	if item_code:
		targets["Item"] = [item_code]

	for mapping in firmware.attributes:
		text = flash_config.render_optional(mapping.value, context)
		if not text:
			continue
		value = _attribute_value(mapping.attribute, text)
		apply_to = mapping.apply_to or "Serial No and Item"
		for parenttype, parents in targets.items():
			if parenttype in apply_to:
				for parent in parents:
					_set_attribute(parenttype, parent, mapping.attribute, value)


def _set_attribute(parenttype, parent, attribute, value):
	"""Replace the value an older flash left, or add the row."""
	existing = frappe.db.get_value(
		ROW_DOCTYPE, {"parenttype": parenttype, "parent": parent, "attribute": attribute}, "name"
	)
	if existing:
		frappe.db.set_value(ROW_DOCTYPE, existing, "value", value)
	else:
		copy_attribute_rows_to(
			parenttype, parent, [frappe._dict(attribute=attribute, value=value, notes=None)]
		)


def _attribute_value(attribute, text):
	"""The `Additional Attribute Value` for this text, created on first use."""
	name = frappe.db.get_value("Additional Attribute Value", {"attribute": attribute, "value": text})
	if name:
		return name
	return (
		frappe.get_doc(
			{
				"doctype": "Additional Attribute Value",
				"attribute": attribute,
				"value": text,
				"abbr": text[:10],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


@frappe.whitelist()
def get_serial_by_board(board_serial):
	"""The ERP serial a board number belongs to, with the firmware it was flashed with."""
	_check_roles()
	serial = (board_serial or "").strip().upper()
	name = frappe.db.get_value("Serial No", {"board_serial": serial}, "name")
	if not name:
		frappe.throw(_("No unit carries board serial {0}").format(frappe.bold(serial)))

	attempt = frappe.db.get_value(
		"Flash Attempt",
		{"serial_no": name, "status": "Done"},
		["name", "firmware_version", "finished_on"],
		as_dict=True,
		order_by="finished_on desc",
	)
	return {"serial_no": name, "board_serial": serial, "last_flash": attempt}
