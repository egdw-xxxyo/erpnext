import frappe

SOURCES = (
	("Production Unit", "work_order", "Work Order"),
	("Production Shift", "workplace", "Workplace"),
	("Scanner", "workplace", "Workplace"),
	("OTDR Measurement", "workplace", "Workplace"),
)


def execute():
	[
		frappe.db.sql(  # nosemgrep: frappe-semgrep-rules.rules.security.frappe-sql-format-injection
			f"""
			update `tab{doctype}` target
			join `tab{source}` src on src.name = target.`{link}`
			set target.company = src.company
			where ifnull(target.company, '') = '' and ifnull(src.company, '') != ''
			"""
		)
		for doctype, link, source in SOURCES
		if frappe.db.has_column(doctype, "company")
	]
