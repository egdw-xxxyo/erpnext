import json

import frappe
from frappe import _

NUMBERS = {"Int": int, "Float": float}


def declared(rows):
	return [
		{
			"fieldname": row.fieldname,
			"label": row.label,
			"fieldtype": row.fieldtype,
			"options": row.options,
			"reqd": bool(row.reqd),
			"filters": json.loads(row.link_filters) if row.link_filters else None,
			"description": row.description,
		}
		for row in rows
	]


def values(row):
	raw = row.get("params") if isinstance(row, dict) else getattr(row, "params", None)
	return frappe._dict(json.loads(raw) if isinstance(raw, str) and raw.strip() else raw or {})


def _blank(value):
	return value in (None, "")


def _bad_link(param, value):
	return not frappe.db.exists(param["options"], {"name": value, **(param["filters"] or {})})


def _bad_number(param, value):
	try:
		NUMBERS[param["fieldtype"]](value)
	except (TypeError, ValueError):
		return True
	return False


def _bad_select(param, value):
	return value not in (param["options"] or "").split("\n")


CHECKS = {"Link": _bad_link, "Int": _bad_number, "Float": _bad_number, "Select": _bad_select}


def problems(label, params, given):
	absent = [_(p["label"]) for p in params if p["reqd"] and _blank(given.get(p["fieldname"]))]
	wrong = [
		_(p["label"])
		for p in params
		if not _blank(given.get(p["fieldname"]))
		and CHECKS.get(p["fieldtype"], lambda *_a: False)(p, given.get(p["fieldname"]))
	]
	return [
		*([_("Hook {0}: fill in {1}").format(label, ", ".join(absent))] if absent else []),
		*([_("Hook {0}: wrong value of {1}").format(label, ", ".join(wrong))] if wrong else []),
	]


def text(params, given):
	return ", ".join(str(given[p["fieldname"]]) for p in params if not _blank(given.get(p["fieldname"])))
