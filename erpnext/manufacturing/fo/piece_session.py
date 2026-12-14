import frappe
from frappe import _
from frappe.utils import cint, flt, format_time, get_datetime, now_datetime

OPEN = "piece_open"
OPENED_AT = "opened_at"
MEASUREMENT = "measurement"
PENDING = "otdr_pending"
KM = "km"

APPLY = "CMD-FO-APPLY-OTDR"
COMMANDS = {APPLY: ("Підставити замір", "Приймання та інвентаризація FO: взяти останній замір рефлектометра")}


def is_open(context, key):
	return bool(context.get(key) or cint(context.get(OPEN)))


def title(context, key):
	return context.get(key) or _("(no number yet)")


def cleared(context, key):
	return {**context, key: None, OPEN: 0, OPENED_AT: None, KM: None, MEASUREMENT: None, PENDING: None}


def opened(context, key, code):
	return {**cleared(context, key), key: code or None, OPEN: 1, OPENED_AT: str(now_datetime())}


def link_measurement(context, number):
	measurement = context.get(MEASUREMENT)
	if measurement and frappe.db.exists("OTDR Measurement", measurement):
		frappe.db.set_value("OTDR Measurement", measurement, "serial_no", number, update_modified=False)


def _device_workplaces(workplace):
	config = frappe.db.get_value("Workplace", workplace, "otdr_configuration")
	if not config:
		return [workplace]
	return frappe.get_all("Workplace", filters={"otdr_configuration": config}, pluck="name") or [workplace]


def _frames(workplaces):
	from erpnext.devices import otdr_target

	scanners = frappe.get_all(
		"Scanner", filters={"workplace": ("in", workplaces), "is_active": 1}, pluck="name"
	)
	return {scanner: otdr_target.session_frame(scanner) for scanner in scanners}


def _held_elsewhere(frames, scanner):
	return {
		(frame.get("context") or {}).get(MEASUREMENT)
		for name, frame in frames.items()
		if name != scanner and (frame.get("context") or {}).get(MEASUREMENT)
	}


def _latest(workplaces, since, exclude):
	rows = frappe.get_all(
		"OTDR Measurement",
		filters={
			"workplace": ("in", workplaces),
			"measurement_type": "SOR",
			"status": "Success",
			"distance_km": (">", 0),
			"serial_no": ("is", "not set"),
			"creation": (">=", get_datetime(since)),
		},
		fields=["name", "distance_km", "creation"],
		order_by="creation desc",
		limit=10,
	)
	return next((row for row in rows if row.name not in exclude), None)


def apply_measurement(e, context, key):
	if not is_open(context, key):
		frappe.throw(_("Open a reel or a piece first"))
	workplaces = _device_workplaces(e.workplace and e.workplace.name)
	exclude = _held_elsewhere(_frames(workplaces), e.scanner and e.scanner.name)
	found = _latest(workplaces, context.get(OPENED_AT) or now_datetime(), exclude)
	if not found:
		frappe.throw(_("No new reflectometer measurement since {0} was opened").format(title(context, key)))
	km = flt(found.distance_km, 3)
	return {**context, KM: km, MEASUREMENT: found.name, PENDING: None}, _("{0}: {1} km.").format(
		title(context, key), km
	)


def _hint(measurement):
	return f"{flt(measurement.distance_km, 3)} км · {format_time(measurement.creation, 'HH:mm')}"


def measured(e):
	from erpnext.devices import otdr_target

	measurement = frappe.db.get_value(
		"OTDR Measurement", e.get("measurement"), ["name", "distance_km", "creation"], as_dict=True
	)
	if not measurement:
		return {"status": "skipped", "reason": _("The measurement was not saved")}
	frames = _frames(_device_workplaces(e.workplace and e.workplace.name))
	waiting = {
		scanner: frame for scanner, frame in frames.items() if cint((frame.get("context") or {}).get(OPEN))
	}
	hint = _hint(measurement)
	[
		otdr_target.save_frame(scanner, {**frame, "context": {**frame["context"], PENDING: hint}})
		for scanner, frame in waiting.items()
	]
	step = (
		_("Press «Apply measurement» on the post")
		if waiting
		else _("Open the reel on the post, then press «Apply measurement»")
	)
	saved = _("Measurement saved: {0} km.").format(flt(measurement.distance_km, 3))
	return {"status": "ok", "reason": f"{saved} {step}"}
