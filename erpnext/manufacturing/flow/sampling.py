import frappe
from frappe.utils import cint


def picked(position, every):
	return every <= 1 or position % every == 0


def _every(stage, work_order):
	return (
		cint(frappe.db.get_value("Work Order", work_order, "sample_inspection_every"))
		or cint(stage.inspection_every)
		or 1
	)


def _position(unit, stage):
	frappe.db.get_value("Work Order", unit.work_order, "name", for_update=True)
	units = frappe.get_all("Production Unit", filters={"work_order": unit.work_order}, pluck="name")
	seen = frappe.get_all(
		"Production Unit Stage",
		filters={
			"parenttype": "Production Unit",
			"parent": ("in", units or [""]),
			"operation": stage.operation,
		},
		pluck="parent",
		distinct=True,
	)
	return len(set(seen) - {unit.name}) + 1


def required(unit, stage):
	if not stage.inspection:
		return False
	earlier = next((row for row in unit.stages if row.operation == stage.operation), None)
	if earlier:
		return bool(earlier.inspection_required)
	every = _every(stage, unit.work_order)
	return every <= 1 or picked(_position(unit, stage), every)
