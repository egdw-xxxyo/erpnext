import frappe


def execute():
	frappe.reload_doc("manufacturing", "doctype", "production_unit_component")
	frappe.db.sql(
		"""
		update `tabProduction Unit Component` component
		join `tabProduction Unit` unit on unit.name = component.parent
		join `tabProcess Route Stage` stage
			on stage.parent = unit.route
			and stage.parenttype = 'Process Route'
			and stage.idx = component.stage_no
		set component.stage_name = stage.stage_name
		where component.parenttype = 'Production Unit'
			and ifnull(component.stage_name, '') = ''
		"""
	)
