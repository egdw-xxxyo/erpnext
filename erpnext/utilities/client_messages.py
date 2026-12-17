import json

import frappe
from frappe.rate_limiter import rate_limit

MAX_EVENTS = 50
MAX_TEXT = 2000
MAX_TRAIL = 20

LEVELS = {"empty": "warning"}


def _logger():
	return frappe.logger("client_messages", allow_site=True, max_size=5_000_000, file_count=10)


def _clip(value, limit=MAX_TEXT):
	if value is None:
		return None
	if not isinstance(value, str):
		value = json.dumps(value, default=str, ensure_ascii=False)
	return value[:limit]


def _clean(event: dict) -> dict:
	out = {
		key: _clip(event.get(key)) for key in ("kind", "title", "message", "indicator", "route", "doc", "at")
	}
	out["stack"] = _clip(event.get("stack"), 4000)
	trail = event.get("trail")
	if isinstance(trail, list):
		out["trail"] = [
			{k: _clip(v, 500) for k, v in step.items()}
			for step in trail[-MAX_TRAIL:]
			if isinstance(step, dict)
		]
	return out


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=300, seconds=60, ip_based=False)
def log(events=None):
	if isinstance(events, str):
		events = json.loads(events)
	if not isinstance(events, list):
		return
	logger = _logger()
	for event in events[:MAX_EVENTS]:
		if not isinstance(event, dict):
			continue
		entry = {"user": frappe.session.user, **_clean(event)}
		getattr(logger, LEVELS.get(entry["kind"], "info"))(json.dumps(entry, ensure_ascii=False))
