import math
from itertools import accumulate

import frappe
from frappe import _
from frappe.utils import flt


def material(unit):
	return [c for c in unit.components if c.warehouse and c.batch_no]


def uom(unit):
	found = material(unit)
	return (found[0].uom or frappe.get_cached_value("Item", found[0].item_code, "stock_uom")) if found else ""


def suggested(unit):
	return next(
		(
			length
			for source in frappe.get_hooks("flow_length_sources")
			for length in [frappe.get_attr(source)(unit)]
			if length is not None
		),
		None,
	)


def _shown(value):
	return f"{flt(value, 3):g}"


def cut(unit, length=None, whole=False):
	if unit.serial_no:
		frappe.throw(_("Unit {0} is already in stock: its material cannot go back").format(unit.name))
	found = material(unit)
	if not found:
		frappe.throw(_("Unit {0} has no material taken from batches").format(unit.name))
	measure = uom(unit)
	wound = sum(flt(c.qty) for c in found)
	length = suggested(unit) if length in (None, "") else flt(length)
	if length is None:
		frappe.throw(_("Enter how much {0} is left on the unit").format(measure))
	if not 0 <= length < wound:
		frappe.throw(
			_("The unit holds {0} {2}, at a break less than that is left: {1} {2}").format(
				_shown(wound), _shown(length), measure
			)
		)
	kept = math.floor(length) if whole else flt(length, 3)
	before = [0, *accumulate(flt(c.qty) for c in found)][:-1]
	return {
		"qty": kept,
		"keep": {c.name: max(min(flt(c.qty), kept - done), 0) for c, done in zip(found, before, strict=True)},
		"reason": _("Break: {0} {2} of {1} {2} left on the unit").format(
			_shown(kept), _shown(wound), measure
		),
	}
