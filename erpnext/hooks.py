app_name = "erpnext"
app_title = "ERPNext"
app_publisher = "Frappe Technologies Pvt. Ltd."
app_description = """ERP made simple"""
app_icon = "fa fa-th"
app_color = "#e74c3c"
app_email = "hello@frappe.io"
app_license = "GNU General Public License (v3)"
source_link = "https://github.com/frappe/erpnext"
app_logo_url = "/assets/erpnext/images/erpnext-logo.svg"
app_home = "/desk"

add_to_apps_screen = [
	{
		"name": app_name,
		"logo": "/assets/erpnext/images/erpnext-logo.svg",
		"title": app_title,
		"route": app_home,
		"has_permission": "erpnext.check_app_permission",
	}
]

develop_version = "15.x.x-develop"

app_include_js = [
	"erpnext.bundle.js",
	"/assets/erpnext/js/custom/todo_planner.js",
	"sales_order_production_route.bundle.js",
	"sales_order_cards.bundle.js",
	"/assets/erpnext/js/custom/doc_help.js",
	"/assets/erpnext/js/custom/helper_guide.js",
]
app_include_css = [
	"erpnext.bundle.css",
	"/assets/erpnext/css/todo_planner.css",
	"procurement_form.bundle.css",
	"repair_form.bundle.css",
]
web_include_css = "erpnext-web.bundle.css"
web_include_js = "erpnext-web.bundle.js"
email_css = "email_erpnext.bundle.css"

app_include_icons = [
	"/assets/erpnext/icons/pos-icons.svg",
]

web_include_icons = [
	"/assets/erpnext/icons/pos-icons.svg",
]

after_request = [
	"erpnext.access_control.denial.attach_denial_context",
	"erpnext.access_control.sensitive.after_request",
]
before_request = [
	"erpnext.access_control.impersonation.enforce_view_mode",
	"erpnext.access_control.sensitive.guard_request",
]
on_logout = "erpnext.access_control.sensitive.clear_unlock_on_logout"
masked_fields = ["erpnext.access_control.sensitive.masked_fields"]

sensitive_data_methods = {
	"Salary History": ["erpnext.payroll_ua.salary_history."],
	"import-file": ["erpnext.import_center.engine."],
	"access-console": [
		"erpnext.access_control.console.",
		"erpnext.access_control.impersonation.get_users",
	],
}

doctype_js = {
	"Issue": [
		"public/js/custom/repair_dialog.js",
		"public/js/custom/repair_form.js",
		"public/js/custom/service_repair.js",
	],
	"Repair Unit": [
		"public/js/custom/repair_dialog.js",
		"public/js/custom/repair_form.js",
		"public/js/custom/repair_unit.js",
	],
	"Repair Settings": "public/js/custom/repair_settings.js",
	"Permission Log": "public/js/custom/permission_log.js",
	"Supplier": "public/js/custom/supplier_paid_vat.js",
	"Purchase Order": "public/js/procurement_receipt_linking.js",
	"Material Request": [
		"public/js/custom/order_justification.js",
		"public/js/custom/procurement_assistant.js",
		"public/js/custom/procurement_form.js",
	],
	"Consolidated Purchase Order": [
		"public/js/custom/procurement_recipient_phone.js",
		"public/js/custom/procurement_waybill.js",
		"public/js/custom/consolidated_purchase_delivery.js",
		"public/js/custom/order_justification.js",
		"public/js/procurement_links.js",
		"public/js/custom/procurement_supplier_item_matching.js",
		"public/js/custom/procurement_vat.js",
		"public/js/custom/procurement_assistant.js",
		"public/js/custom/procurement_form.js",
	],
	"Recurring Purchase": "public/js/custom/procurement_form.js",
	"Buying Settings": "public/js/procurement_links.js",
	"Company Access Scope": "public/js/access_control/company_access.js",
	"User Company Access": "public/js/access_control/company_access.js",
	"User": "public/js/custom/user_company_access_button.js",
	"Address": "public/js/address.js",
	"Work Order": "public/js/custom/work_order_progress.js",
	"Job Card": "public/js/custom/job_card.js",
	"Project": "public/js/custom/project_board_link.js",
	"Task": "public/js/custom/project_board_link.js",
	"BOM": [
		"public/js/custom/bom_capacity.js",
		"public/js/custom/bom_firmware.js",
		"public/js/custom/bom_eskd.js",
	],
	"Item": ["public/js/custom/bom_capacity.js", "public/js/custom/item_eskd.js"],
	"Communication": "public/js/communication.js",
	"Event": "public/js/event.js",
	"Newsletter": "public/js/newsletter.js",
	"Contact": "public/js/contact.js",
	"Notification Settings": "public/js/custom/notification_settings.js",
	"Role": "public/js/custom/role.js",
	"Email Account": "public/js/custom/email_account.js",
	# «Угода»: approval lock + the Sales Order fulfilment panel
	"Quotation": "public/js/custom/quotation.js",
	"Lead": "public/js/custom/lead.js",
	# оклади працівника по періодах — секція на картці
	"Employee": [
		"public/js/custom/employee_salary_history.js",
		"public/js/custom/employee_earnings.js",
		"public/js/custom/employee_attendance_sheet.js",
		"public/js/custom/employee_overview.js",
		"public/js/custom/employee_insurance.js",
	],
	# сканер серійних / партійних номерів на самому комплекті
	"Serial and Batch Bundle": "public/js/custom/serial_and_batch_bundle.js",
	"Batch": [
		"public/js/custom/batch_qc.js",
		"public/js/custom/batch_posting.js",
		"public/js/custom/fo_batch.js",
		"public/js/custom/unit_genealogy.js",
	],
	"Serial No": "public/js/custom/unit_genealogy.js",
	"Process Route": "manufacturing/doctype/process_route/route_simulator.js",
	"Warehouse Flow": "manufacturing/doctype/process_route/route_simulator.js",
	"Workstation": "public/js/custom/fo_workstation.js",
	# prefill the Responsible Employee dimension with the Employee of the current user
	"Stock Entry": [
		"public/js/responsible_employee.js",
		"public/js/custom/package_shipping.js",
		"public/js/custom/serial_duplicates.js",
	],
	"Purchase Receipt": [
		"public/js/responsible_employee.js",
		"public/js/custom/serial_duplicates.js",
		"public/js/custom/procurement_recipient_phone.js",
		"public/js/custom/procurement_waybill.js",
		"public/js/custom/purchase_receipt_parcel.js",
		"public/js/custom/purchase_receipt_form.js",
		"public/js/custom/procurement_form.js",
	],
	"Purchase Invoice": [
		"public/js/custom/order_justification.js",
		"public/js/custom/supplier_vat_display.js",
		"public/js/responsible_employee.js",
		"public/js/procurement_supplier_invoice_files.js",
		"public/js/invoice_payment_route.js",
		"public/js/custom/serial_duplicates.js",
		"public/js/custom/purchase_invoice_form.js",
		"public/js/custom/procurement_form.js",
	],
	"Payment Request": [
		"public/js/custom/order_justification.js",
		"public/js/custom/supplier_vat_display.js",
		"public/js/procurement_supplier_invoice_files.js",
		"public/js/invoice_payment_route.js",
		"public/js/custom/payment_request_form.js",
		"public/js/custom/procurement_form.js",
	],
	"Payment Entry": [
		"public/js/procurement_supplier_invoice_files.js",
		"public/js/custom/supplier_vat_display.js",
		"public/js/custom/payment_entry_form.js",
		"public/js/custom/procurement_form.js",
	],
	"Sales Order": [
		"public/js/custom/sales_order_packing.js",
		"public/js/custom/sales_order_recipients.js",
		"public/js/custom/sales_order_wizard.js",
		"public/js/custom/sales_order_form.js",
		"public/js/custom/procurement_form.js",
		"public/js/custom/sales_order_production.js",
		"public/js/custom/sales_item_variants.js",
		"public/js/custom/sales_order_variant_picker.js",
		"public/js/custom/bpak_variant_picker.js",
		"public/js/custom/sales_order_bpak.js",
	],
	"BpAK": [
		"public/js/custom/sales_item_variants.js",
		"public/js/custom/sales_order_variant_picker.js",
		"public/js/custom/bpak_variant_picker.js",
		"public/js/custom/bpak_form.js",
		"public/js/custom/procurement_form.js",
	],
	"Production Request": [
		"public/js/custom/sales_item_variants.js",
		"public/js/custom/production_request_form.js",
		"public/js/custom/procurement_form.js",
	],
	"Delivery Note": [
		"public/js/responsible_employee.js",
		"public/js/custom/package_shipping.js",
		"public/js/custom/serial_duplicates.js",
	],
	"Sales Invoice": [
		"public/js/responsible_employee.js",
		"public/js/custom/package_shipping.js",
		"public/js/custom/serial_duplicates.js",
	],
	"Stock Reconciliation": "public/js/responsible_employee.js",
}
doctype_list_js = {
	"Batch": "public/js/custom/batch_posting_list.js",
	"Workstation": "public/js/custom/fo_workstation_list.js",
	"Repair Unit": "public/js/custom/repair_unit_list.js",
	"Purchase Invoice": "public/js/custom/purchase_invoice_vat_list.js",
	"ToDo": "public/js/custom/todo_list.js",
	"View Log": "public/js/custom/view_log_list.js",
	"Access Log": "public/js/custom/access_log_list.js",
	"Permission Log": "public/js/custom/permission_log_list.js",
	"Activity Log": "public/js/custom/activity_log_list.js",
	"Sensitive Access Log": [
		"public/js/access_control/sensitive_log.js",
		"public/js/custom/sensitive_access_log_list.js",
	],
	"Code List": [
		"edi/doctype/code_list/code_list_import.js",
	],
	"Common Code": [
		"edi/doctype/code_list/code_list_import.js",
	],
}

page_js = {
	"print": "public/js/print.js",
	"sensitive-data-monitor": "public/js/access_control/sensitive_log.js",
}

override_doctype_class = {
	"Address": "erpnext.accounts.custom.address.ERPNextAddress",
	"Attendance": "erpnext.payroll_ua.overrides.attendance.Attendance",
	"Leave Application": "erpnext.payroll_ua.overrides.leave_application.LeaveApplication",
}

extend_doctype_class = {
	"Task": ["erpnext.projects.board.task_class.BoardTask"],
	"Issue": ["erpnext.support.request_intake.SupportRequestIntake"],
	"Assignment Rule": ["erpnext.support.repair_assignment.RepairAssignmentRule"],
	"Purchase Invoice": ["erpnext.buying.recurring_purchase.RecurringPurchaseInvoice"],
	"Employee": ["erpnext.hr.employee_full_name.EmployeeFullName"],
	"Email Account": ["erpnext.correspondence.email_account.ForwardingEmailAccount"],
	"Quality Inspection": ["erpnext.stock.inspection_formula.InspectionFormulaContext"],
	"Work Order": ["erpnext.manufacturing.flow.work_order.SerialAtStageWorkOrder"],
	"Stock Entry": ["erpnext.manufacturing.flow.work_order.SerialAtStageStockEntry"],
}

scan_resolvers = [
	"erpnext.manufacturing.flow.scan.resolve",
	"erpnext.manufacturing.fo.scan.resolve",
]

flow_measurement_handlers = ["erpnext.manufacturing.fo.otdr.measurement_handler"]

flow_length_sources = ["erpnext.manufacturing.fo.otdr.fiber_length"]

builtin_workplace_flows = [
	"erpnext.stock.warehouse_flow.flow",
	"erpnext.manufacturing.flow.post_flow.flow",
]

scanner_session_panels = [
	"erpnext.manufacturing.flow.checklist.session_panel",
	"erpnext.manufacturing.flow.stage_materials.session_panel",
	"erpnext.manufacturing.flow.active_order.session_panel",
	"erpnext.manufacturing.flow.counted.session_panel",
	"erpnext.manufacturing.flow.nonconforming.session_panel",
	"erpnext.manufacturing.flow.blank_post.session_panel",
	"erpnext.manufacturing.flow.post_flow.session_panel",
	"erpnext.manufacturing.flow.printing.session_panel",
	"erpnext.stock.warehouse_flow.session_panel",
]

scanner_context_fields = [
	"erpnext.manufacturing.flow.measure.session_fields",
	"erpnext.manufacturing.flow.batches.session_fields",
	"erpnext.manufacturing.flow.buttons.session_fields",
]

measurement_adapters = ["values:erpnext.manufacturing.flow.measure.values_adapter"]


override_whitelisted_methods = {
	"frappe.www.contact.send_message": "erpnext.templates.utils.send_message",
	"frappe.desk.form.assign_to.add": "erpnext.buying.procurement_assignment.add",
	"frappe.desk.form.assign_to.add_multiple": "erpnext.buying.procurement_assignment.add_multiple",
	"frappe.model.workflow.apply_workflow": "erpnext.accounts.payment_workflow_reason.apply_workflow",
	"erpnext.stock.doctype.material_request.material_request.make_purchase_order": "erpnext.buying.procurement_automation.make_purchase_order",
	"erpnext.stock.doctype.material_request.material_request.make_purchase_order_based_on_supplier": "erpnext.buying.procurement_automation.make_purchase_order_based_on_supplier",
	"erpnext.stock.doctype.material_request.material_request.make_request_for_quotation": "erpnext.buying.procurement_automation.make_request_for_quotation",
	"erpnext.stock.doctype.material_request.material_request.make_supplier_quotation": "erpnext.buying.procurement_automation.make_supplier_quotation",
}

# Internal Employee Chat — messages/threads are visible only to their participants.
permission_query_conditions = {
	"Payment Request": "erpnext.accounts.payment_request_permissions.get_permission_query_conditions",
	"Chat Thread": "erpnext.crm.doctype.chat_thread.chat_thread.get_permission_query_conditions",
	"Chat Message": "erpnext.crm.doctype.chat_message.chat_message.get_permission_query_conditions",
	"Chat Encryption Key": "erpnext.crm.doctype.chat_encryption_key.chat_encryption_key.get_permission_query_conditions",
	"Chat Thread Key": "erpnext.crm.doctype.chat_thread_key.chat_thread_key.get_permission_query_conditions",
	# Chat attachments never appear in a File list query (file library picker, File list view).
	"File": "erpnext.crm.chat_files.get_permission_query_conditions",
	# Revisions, satellites and journal entries are visible exactly where their document is.
	"Technical Document Revision": "erpnext.technical_documentation.permissions.revision_query_conditions",
	"Technical Document Relation": "erpnext.technical_documentation.permissions.relation_query_conditions",
	"Product Modification": "erpnext.technical_documentation.permissions.modification_query_conditions",
	"Technical Document Audit Entry": "erpnext.technical_documentation.permissions.audit_entry_query_conditions",
	# Disabled label templates are soft-deleted: gone from lists and pickers, still printable by name.
	"Label Template": "erpnext.devices.doctype.label_template.label_template.get_permission_query_conditions",
	# WhatsApp chats and messages are visible only on the numbers the user is assigned to.
	"WhatsApp Chat": "erpnext.crm.whatsapp_access.chat_query_conditions",
	"WhatsApp Message": "erpnext.crm.whatsapp_access.message_query_conditions",
	"*": "erpnext.access_control.sensitive.query_conditions",
}

# Access to a parent document reaches its children: whoever can see a Project can see that
# Project's Tasks and Timesheets. Resolved in `frappe.share.get_inherited_shared`, so it
# holds for list views, reports and single-document permission checks alike.
share_access_inheritance = [
	{"doctype": "Task", "fieldname": "project", "parent_doctype": "Project"},
	{"doctype": "Task", "fieldname": "parent_task", "parent_doctype": "Task"},
	{"doctype": "Timesheet", "fieldname": "parent_project", "parent_doctype": "Project"},
	{
		"doctype": "Technical Document Section",
		"fieldname": "parent_technical_document_section",
		"parent_doctype": "Technical Document Section",
	},
	{
		"doctype": "Technical Document",
		"fieldname": "section",
		"parent_doctype": "Technical Document Section",
	},
	{
		"doctype": "Technical Document Revision",
		"fieldname": "technical_document",
		"parent_doctype": "Technical Document",
	},
	{
		"doctype": "Technical Document Relation",
		"fieldname": "main_document",
		"parent_doctype": "Technical Document",
	},
	{
		"doctype": "Product Modification",
		"fieldname": "technical_document",
		"parent_doctype": "Technical Document",
	},
	{
		"doctype": "Technical Document Audit Entry",
		"fieldname": "document",
		"parent_doctype": "Technical Document",
	},
]

has_permission = {
	# Leads in a final status are read-only until a Sales Manager returns them.
	"Lead": "erpnext.crm.doctype.lead.lead.has_permission",
	# Opportunities in a final status are read-only until a Sales Manager reopens them.
	"Opportunity": "erpnext.crm.opportunity_rules.has_permission",
	"Payment Request": "erpnext.accounts.payment_request_permissions.has_permission",
	"Chat Thread": "erpnext.crm.doctype.chat_thread.chat_thread.has_permission",
	"Chat Message": "erpnext.crm.doctype.chat_message.chat_message.has_permission",
	"Chat Encryption Key": "erpnext.crm.doctype.chat_encryption_key.chat_encryption_key.has_permission",
	"Chat Thread Key": "erpnext.crm.doctype.chat_thread_key.chat_thread_key.has_permission",
	"Technical Document Revision": "erpnext.technical_documentation.permissions.revision_has_permission",
	"Technical Document Relation": "erpnext.technical_documentation.permissions.relation_has_permission",
	"Product Modification": "erpnext.technical_documentation.permissions.modification_has_permission",
	"Technical Document Audit Entry": "erpnext.technical_documentation.permissions.audit_entry_has_permission",
	"WhatsApp Chat": "erpnext.crm.whatsapp_access.has_permission",
	"WhatsApp Message": "erpnext.crm.whatsapp_access.has_permission",
	"*": "erpnext.access_control.sensitive.has_permission",
}

welcome_email = "erpnext.setup.utils.welcome_email"

# setup wizard
setup_wizard_requires = "assets/erpnext/js/setup_wizard.js"
setup_wizard_stages = "erpnext.setup.setup_wizard.setup_wizard.get_setup_stages"

after_install = [
	"erpnext.setup.install.after_install",
	"erpnext.setup.helper_guides.seed",
	"erpnext.selling.doctype.sales_order.production_route_setup.setup",
]
before_migrate = "erpnext.setup.payment_workflow_setup.before_migrate"

after_app_install = "erpnext.setup.install.after_app_install"
after_app_uninstall = "erpnext.setup.install.after_app_uninstall"
after_migrate = [
	"erpnext.technical_documentation.eskd_spec_print.ensure_print_format",
	"erpnext.import_center.seed.seed_import_scripts",
	"erpnext.patches.setup_custom_fields.setup_service_repair_fields",
	"erpnext.support.repair_units_setup.execute",
	"erpnext.setup.payment_workflow_setup.after_migrate",
	"erpnext.setup.procurement_workflow_setup.after_migrate",
	"erpnext.selling.doctype.sales_order.production_route_setup.setup",
	"erpnext.buying.recurring_purchase.setup",
	"erpnext.manufacturing.doctype.release_note.release_note.sync_release_notes",
	"erpnext.devices.app_version.sync_required_app_version",
	"erpnext.payroll_ua.setup.setup_attendance_sheet",
	"erpnext.crm.crm_sidebar.add_chat_pages",
	"erpnext.crm.crm_sidebar.add_commercial_offer",
	"erpnext.crm.crm_sidebar.add_client_base",
	"erpnext.manufacturing.manufacturing_sidebar.add_production_line_pages",
	"erpnext.manufacturing.capacity_setup.after_migrate",
	"erpnext.setup.organization_sidebar.add_organization_links",
	"erpnext.buying.buying_sidebar.add_buying_links",
	"erpnext.projects.projects_sidebar.add_project_links",
	"erpnext.stock.stock_sidebar.add_stock_links",
	"erpnext.access_control.sidebar.add_access_links",
	"erpnext.import_center.data_sidebar.add_data_links",
	"erpnext.access_control.company_access.sync_all",
]

boot_session = "erpnext.startup.boot.boot_session"
notification_config = "erpnext.startup.notifications.get_notification_config"
get_help_messages = "erpnext.utilities.activation.get_help_messages"
leaderboards = "erpnext.startup.leaderboard.get_leaderboards"
filters_config = "erpnext.startup.filters.get_filters_config"
additional_print_settings = "erpnext.controllers.print_settings.get_print_settings"

on_session_creation = "erpnext.portal.utils.create_customer_or_supplier"

treeviews = [
	"Account",
	"Cost Center",
	"Warehouse",
	"Item Group",
	"Customer Group",
	"Supplier Group",
	"Sales Person",
	"Territory",
	"Department",
	"Technical Document Section",
]

demo_master_doctypes = [
	"item_group",
	"item",
	"customer_group",
	"supplier_group",
	"customer",
	"supplier",
]
demo_transaction_doctypes = [
	"purchase_order",
	"sales_order",
]

jinja = {
	"methods": [
		"erpnext.stock.serial_batch_bundle.get_serial_or_batch_nos",
	],
}

# website
webform_list_context = "erpnext.controllers.website_list_for_contact.get_webform_list_context"

calendars = ["Task", "Work Order", "Sales Order", "Holiday List", "ToDo"]

website_generators = ["BOM", "Sales Partner"]

website_context = {
	"favicon": "/assets/erpnext/images/erpnext-favicon.svg",
	"splash_image": "/assets/erpnext/images/erpnext-logo.svg",
}

# nosemgrep
website_route_rules = [
	{"from_route": "/orders", "to_route": "Sales Order"},
	{
		"from_route": "/orders/<path:name>",
		"to_route": "order",
		"defaults": {"doctype": "Sales Order", "parents": [{"label": "Orders", "route": "orders"}]},
	},
	{"from_route": "/invoices", "to_route": "Sales Invoice"},
	{
		"from_route": "/invoices/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Sales Invoice",
			"parents": [{"label": "Invoices", "route": "invoices"}],
		},
	},
	{"from_route": "/supplier-quotations", "to_route": "Supplier Quotation"},
	{
		"from_route": "/supplier-quotations/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Supplier Quotation",
			"parents": [{"label": "Supplier Quotation", "route": "supplier-quotations"}],
		},
	},
	{"from_route": "/purchase-orders", "to_route": "Purchase Order"},
	{
		"from_route": "/purchase-orders/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Purchase Order",
			"parents": [{"label": "Purchase Order", "route": "purchase-orders"}],
		},
	},
	{
		"from_route": "/purchase-orders/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Purchase Order",
			"parents": [{"label": "Purchase Order", "route": "purchase-orders"}],
		},
	},
	{"from_route": "/purchase-invoices", "to_route": "Purchase Invoice"},
	{
		"from_route": "/purchase-invoices/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Purchase Invoice",
			"parents": [{"label": "Purchase Invoice", "route": "purchase-invoices"}],
		},
	},
	{"from_route": "/quotations", "to_route": "Quotation"},
	{
		"from_route": "/quotations/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Quotation",
			"parents": [{"label": "Quotations", "route": "quotations"}],
		},
	},
	{"from_route": "/shipments", "to_route": "Delivery Note"},
	{
		"from_route": "/shipments/<path:name>",
		"to_route": "order",
		"defaults": {
			"doctype": "Delivery Note",
			"parents": [{"label": "Shipments", "route": "shipments"}],
		},
	},
	{"from_route": "/rfq", "to_route": "Request for Quotation"},
	{
		"from_route": "/rfq/<path:name>",
		"to_route": "rfq",
		"defaults": {
			"doctype": "Request for Quotation",
			"parents": [{"label": "Request for Quotation", "route": "rfq"}],
		},
	},
	{"from_route": "/addresses", "to_route": "Address"},
	{
		"from_route": "/addresses/<path:name>",
		"to_route": "addresses",
		"defaults": {"doctype": "Address", "parents": [{"label": "Addresses", "route": "addresses"}]},
	},
	{"from_route": "/boms", "to_route": "BOM"},
	{"from_route": "/timesheets", "to_route": "Timesheet"},
	{"from_route": "/material-requests", "to_route": "Material Request"},
	{
		"from_route": "/material-requests/<path:name>",
		"to_route": "material_request_info",
		"defaults": {
			"doctype": "Material Request",
			"parents": [{"label": "Material Request", "route": "material-requests"}],
		},
	},
	{"from_route": "/project", "to_route": "Project"},
	{"from_route": "/tasks", "to_route": "Task"},
	{"from_route": "/banking/<path:app_path>", "to_route": "banking"},
]

standard_navbar_items = [
	{
		"item_label": "Delete Demo Data",
		"item_type": "Action",
		"action": "erpnext.demo.clear_demo();",
		"is_standard": 1,
		"condition": "eval: frappe.boot.sysdefaults.demo_company && frappe.boot.sysdefaults.demo_company.length > 0",
		"icon": "trash",
	},
	{
		"item_label": "My Access Requests",
		"item_type": "Action",
		"action": "frappe.set_route('List', 'Access Request', {user: frappe.session.user})",
		"is_standard": 1,
		"icon": "lock-keyhole",
	},
	{
		"item_label": "Change PIN",
		"item_type": "Action",
		"action": "erpnext.sensitive_data.change_dialog()",
		"is_standard": 1,
		"condition": "eval: frappe.boot.sensitive_data && frappe.boot.sensitive_data.enabled && frappe.boot.sensitive_data.has_pin",
		"icon": "key-round",
	},
	{
		"item_label": "Ops Dashboard",
		"item_type": "Action",
		"action": "window.open(location.protocol + '//' + location.hostname + ':8081/', '_blank')",
		"is_standard": 1,
		"condition": "eval: frappe.user.has_role('System Manager')",
		"icon": "server",
	},
]

standard_portal_menu_items = [
	{"title": "Projects", "route": "/project", "reference_doctype": "Project", "role": "Customer"},
	{
		"title": "Request for Quotations",
		"route": "/rfq",
		"reference_doctype": "Request for Quotation",
		"role": "Supplier",
	},
	{
		"title": "Supplier Quotation",
		"route": "/supplier-quotations",
		"reference_doctype": "Supplier Quotation",
		"role": "Supplier",
	},
	{
		"title": "Purchase Orders",
		"route": "/purchase-orders",
		"reference_doctype": "Purchase Order",
		"role": "Supplier",
	},
	{
		"title": "Purchase Invoices",
		"route": "/purchase-invoices",
		"reference_doctype": "Purchase Invoice",
		"role": "Supplier",
	},
	{
		"title": "Quotations",
		"route": "/quotations",
		"reference_doctype": "Quotation",
		"role": "Customer",
	},
	{
		"title": "Orders",
		"route": "/orders",
		"reference_doctype": "Sales Order",
		"role": "Customer",
	},
	{
		"title": "Invoices",
		"route": "/invoices",
		"reference_doctype": "Sales Invoice",
		"role": "Customer",
	},
	{
		"title": "Shipments",
		"route": "/shipments",
		"reference_doctype": "Delivery Note",
		"role": "Customer",
	},
	{"title": "Issues", "route": "/issues", "reference_doctype": "Issue", "role": "Customer"},
	{"title": "Addresses", "route": "/addresses", "reference_doctype": "Address", "role": "Customer"},
	{
		"title": "Timesheets",
		"route": "/timesheets",
		"reference_doctype": "Timesheet",
		"role": "Customer",
	},
	{"title": "Newsletter", "route": "/newsletters", "reference_doctype": "Newsletter"},
	{
		"title": "Material Request",
		"route": "/material-requests",
		"reference_doctype": "Material Request",
		"role": "Customer",
	},
	{"title": "Appointment Booking", "route": "/book_appointment"},
]

sounds = [
	{"name": "incoming-call", "src": "/assets/erpnext/sounds/incoming-call.mp3", "volume": 0.2},
	{"name": "call-disconnect", "src": "/assets/erpnext/sounds/call-disconnect.mp3", "volume": 0.2},
	{"name": "numpad-touch", "src": "/assets/erpnext/sounds/numpad-touch.mp3", "volume": 0.8},
	# Chat notification chime. The file ships with frappe but frappe leaves it
	# unregistered (commented out in its hooks), so no <audio id="sound-chime">
	# element is rendered and play_sound("chime") silently fails. Register it here.
	{"name": "chime", "src": "/assets/frappe/sounds/chime.mp3", "volume": 0.3},
]

has_upload_permission = {"Employee": "erpnext.setup.doctype.employee.employee.has_upload_permission"}

has_website_permission = {
	"Sales Order": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Quotation": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Sales Invoice": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Supplier Quotation": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Purchase Order": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Purchase Invoice": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Material Request": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Delivery Note": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Issue": "erpnext.support.doctype.issue.issue.has_website_permission",
	"Timesheet": "erpnext.controllers.website_list_for_contact.has_website_permission",
	"Project": "erpnext.controllers.website_list_for_contact.has_website_permission",
}


period_closing_doctypes = [
	"Sales Invoice",
	"Purchase Invoice",
	"Journal Entry",
	"Bank Clearance",
	"Stock Entry",
	"Dunning",
	"Invoice Discounting",
	"Payment Entry",
	"Period Closing Voucher",
	"Process Deferred Accounting",
	"Asset",
	"Asset Capitalization",
	"Asset Repair",
	"Delivery Note",
	"Landed Cost Voucher",
	"Purchase Receipt",
	"Stock Reconciliation",
	"Subcontracting Receipt",
]

override_doctype_dashboards = {
	"Contact": "erpnext.crm.dashboard_overrides.get_contact_dashboard_data",
	"Lead": "erpnext.crm.dashboard_overrides.get_lead_dashboard_data",
}

doc_events = {
	"List Filter": {"on_trash": "erpnext.utilities.todo.prevent_default_filter_deletion"},
	"*": {
		"before_validate": "erpnext.utilities.nested_set.keep_tree_position",
		"validate": [
			"erpnext.support.doctype.service_level_agreement.service_level_agreement.apply",
			"erpnext.setup.doctype.transaction_deletion_record.transaction_deletion_record.check_for_running_deletion_job",
			# keep reusable Additional Attribute Row tables consistent on any DocType that carries one
			"erpnext.stock.additional_attributes.validate_additional_attributes",
		],
		"on_trash": "erpnext.crm.doctype.chat_thread.chat_thread.on_reference_deleted",
		# share what a group member creates with the whole group
		"after_insert": "erpnext.setup.doctype.employee_group.group_access.auto_share_on_insert",
		"before_print": "erpnext.access_control.sensitive.mask_print",
	},
	tuple(period_closing_doctypes): {
		"validate": "erpnext.accounts.doctype.accounting_period.accounting_period.validate_accounting_period_on_doc_save",
	},
	(
		"Stock Entry",
		"Purchase Receipt",
		"Purchase Invoice",
		"Delivery Note",
		"Sales Invoice",
		"Stock Reconciliation",
	): {
		"validate": "erpnext.stock.responsible_employee.validate_responsible_employee",
	},
	# a serial number is one unit: a scanned box listed twice is refused on save
	(
		"Stock Entry",
		"Purchase Receipt",
		"Purchase Invoice",
		"Delivery Note",
		"Sales Invoice",
	): {
		"validate": "erpnext.stock.serial_duplicate_guard.validate_unique_serials",
	},
	# a serial number is one unit, so its holder belongs on the Serial No itself
	"Stock Ledger Entry": {
		"on_submit": "erpnext.stock.responsible_employee.set_serial_no_responsible",
	},
	"Designation": {
		"on_update": "erpnext.hr.designation_translation.sync_employee_designation_name_en",
	},
	"Department": {
		"on_update": "erpnext.hr.designation_translation.sync_employee_department_name_en",
	},
	"Sales Order": {
		"onload": "erpnext.selling.doctype.sales_order.production_route.onload",
		"before_submit": [
			"erpnext.selling.doctype.production_request.production_request.validate_pending_requests",
			"erpnext.stock.doctype.bpak.bpak.create_bpaks_on_so_submit",
			"erpnext.selling.doctype.sales_order.production_route.initialize",
		],
		"on_submit": "erpnext.selling.doctype.sales_order.production_route.assign_initial_review",
		"validate": [
			"erpnext.crm.utils.set_military_unit_from_party",
			"erpnext.selling.quotation_rules.validate_sales_order_against_quotation",
			"erpnext.selling.doctype.production_request.production_request.validate_order_configuration",
			"erpnext.selling.doctype.sales_order.variant_selection.validate_selected_variants",
			"erpnext.selling.doctype.sales_order.production_route.preserve_state",
		],
		"before_update_after_submit": "erpnext.selling.doctype.sales_order.production_route.preserve_state",
		"before_cancel": "erpnext.selling.doctype.sales_order.production_route.preserve_state",
		"on_cancel": "erpnext.selling.doctype.sales_order.production_route.cancel",
	},
	"Lead": {
		"validate": "erpnext.crm.lead_rules.validate",
	},
	"Opportunity": {
		"validate": [
			"erpnext.crm.doctype.opportunity_participant.opportunity_participant.fill_participant_names",
			"erpnext.crm.utils.set_military_unit_from_party",
			"erpnext.crm.opportunity_rules.validate",
		],
	},
	"Issue": {
		"on_update": "erpnext.support.repair_units.sync_priority",
		"validate": [
			"erpnext.crm.utils.set_military_unit_from_party",
			"erpnext.support.service_repair.validate_issue",
		],
	},
	"Customer": {
		"after_insert": "erpnext.crm.doctype.prospect.prospect.propagate_customer_to_leads",
	},
	"Quotation": {
		"on_update": "erpnext.selling.doctype.quotation_version.quotation_version.snapshot_quotation",
		"validate": [
			"erpnext.crm.utils.set_military_unit_from_party",
			"erpnext.selling.quotation_rules.validate",
		],
		"before_cancel": "erpnext.selling.quotation_rules.before_cancel",
		"after_insert": "erpnext.crm.opportunity_rules.mark_converted_to_quotation",
	},
	"WhatsApp Message": {
		"after_insert": [
			"erpnext.crm.page.whatsapp_chat.whatsapp_chat.notify_new_message",
			"erpnext.crm.chat_media.queue_thumbnail",
		],
		"on_update": [
			"erpnext.crm.page.whatsapp_chat.whatsapp_chat.notify_new_message",
			"erpnext.crm.chat_media.queue_thumbnail",
		],
	},
	"Chat Message": {
		"after_insert": "erpnext.crm.chat_media.queue_thumbnail",
	},
	# A chat attachment stays inside its thread — it cannot be re-attached elsewhere.
	"File": {
		"before_insert": "erpnext.crm.chat_files.block_reuse",
	},
	# group membership and auto-share config are cached, drop the cache when they change
	"Employee Group": {
		"on_update": "erpnext.setup.doctype.employee_group.group_access.on_group_update",
		"on_trash": "erpnext.setup.doctype.employee_group.group_access.clear_group_cache",
	},
	"Stock Entry": {
		"validate": [
			"erpnext.support.service_repair.validate_stock_entry",
			"erpnext.crm.doctype.lead_expense.lead_expense.validate_stock_entry",
			# a packed box is issued whole and marked Shipped
			"erpnext.stock.package_shipping.validate_whole_packages",
		],
		"on_submit": [
			"erpnext.support.service_repair.submit_stock_entry",
			"erpnext.stock.transfer_receipts.ensure_receipt_posted",
			"erpnext.stock.package_shipping.mark_shipped",
			"erpnext.stock.doctype.material_request.material_request.update_completed_and_requested_qty",
			# record which fiber reel each produced optical spool was wound from
			"erpnext.devices.spool_lineage.stamp_source_batch",
			"erpnext.crm.doctype.lead_expense.lead_expense.sync_stock_entry_status",
			"erpnext.stock.batch_posting.sync",
		],
		"before_cancel": "erpnext.stock.batch_posting.sync",
		"on_cancel": [
			"erpnext.support.service_repair.cancel_stock_entry",
			"erpnext.stock.doctype.material_request.material_request.update_completed_and_requested_qty",
			"erpnext.crm.doctype.lead_expense.lead_expense.sync_stock_entry_status",
			# a consumption issued for this entry goes back with it
			"erpnext.manufacturing.consumption.cancel_for_source",
			# a packing transfer's «Упаковка» note on the serials goes back with it
			"erpnext.manufacturing.packing.unpack_on_cancel",
			"erpnext.stock.package_shipping.revert_shipped",
		],
		"after_insert": "erpnext.crm.doctype.lead_expense.lead_expense.sync_stock_entry_status",
		"on_trash": "erpnext.crm.doctype.lead_expense.lead_expense.sync_stock_entry_status",
		# a serial is issued only after the receipt that brought it in is posted, and only from where it is
		"before_submit": [
			"erpnext.stock.serial_receipt_guard.block_unreceived",
			"erpnext.stock.serial_location_guard.validate_serials_at_source",
		],
	},
	# the route of a unit: which BOM step puts it into stock, and the steps after that
	"BOM": {
		"validate": [
			"erpnext.manufacturing.unit_route.validate_bom",
			"erpnext.manufacturing.flashing.validate_bom_firmware",
			"erpnext.technical_documentation.bom_eskd.validate_bom",
		],
		"before_update_after_submit": "erpnext.technical_documentation.bom_eskd.validate_bom",
	},
	# a card of a flashing operation freezes the firmware version it will flash
	"Job Card": {"before_insert": "erpnext.manufacturing.flashing.stamp_job_card"},
	# a unit waiting for packing is stock but not sellable
	"Delivery Note": {
		"before_submit": [
			"erpnext.selling.doctype.sales_order.production_route.validate_operational_release",
			"erpnext.manufacturing.packing.block_unpacked_delivery",
			# a serial ships only after the receipt that brought it in is posted
			"erpnext.stock.serial_receipt_guard.block_unreceived",
		],
		# a packed box ships whole and is marked Shipped
		"validate": "erpnext.stock.package_shipping.validate_whole_packages",
		"on_submit": "erpnext.stock.package_shipping.mark_shipped",
		"on_cancel": "erpnext.stock.package_shipping.revert_shipped",
	},
	"Work Order": {
		"validate": "erpnext.selling.doctype.sales_order.production_route.validate_work_order",
		"before_validate": [
			"erpnext.manufacturing.unit_route.drop_after_stock_operations",
			"erpnext.manufacturing.flow.tiers.keep_single_level",
		],
	},
	# every desk notification is mirrored to WhatsApp for users who opted into CallMeBot,
	# and pushed to the mobile app's registered devices
	"Notification Log": {
		"after_insert": [
			"erpnext.erpnext_integrations.callmebot.on_notification_log",
			"erpnext.crm.notification_push.on_notification_log",
		],
	},
	# which channels reach the user away from the desk, kept on their Employee
	"Notification Settings": {
		"on_update": "erpnext.crm.notification_channels.on_notification_settings_update",
	},
	"User": {
		"after_insert": "frappe.contacts.doctype.contact.contact.update_contact",
		"validate": [
			"erpnext.setup.doctype.employee.employee.validate_employee_role",
			"erpnext.access_control.role_guard.guard_access_manager_role",
		],
		"on_update": [
			"erpnext.portal.utils.set_default_role",
			"erpnext.access_control.company_access.on_user_update",
		],
	},
	"User Permission": {
		"on_update": "erpnext.access_control.company_access.on_user_permission_change",
		"after_delete": "erpnext.access_control.company_access.on_user_permission_change",
	},
	"Communication": {
		"on_update": [
			"erpnext.support.doctype.service_level_agreement.service_level_agreement.on_communication_update",
			"erpnext.support.doctype.issue.issue.set_first_response_time",
		],
		"after_insert": [
			"erpnext.crm.utils.link_communications_with_prospect",
			"erpnext.crm.utils.update_modified_timestamp",
			"erpnext.correspondence.mail_forward.on_communication_insert",
		],
	},
	"Event": {
		"after_insert": "erpnext.crm.utils.link_events_with_prospect",
	},
	"Contact Us Settings": {
		"on_update": "erpnext.crm.utils.disable_opportunity_creation_on_contact_us_disabled",
	},
	"Sales Invoice": {
		"validate": "erpnext.stock.package_shipping.validate_whole_packages",
		"before_submit": [
			"erpnext.selling.doctype.sales_order.production_route.validate_operational_release",
			"erpnext.stock.serial_receipt_guard.block_unreceived",
		],
		"on_submit": [
			"erpnext.regional.italy.utils.sales_invoice_on_submit",
			"erpnext.stock.package_shipping.mark_shipped",
		],
		"on_cancel": [
			"erpnext.regional.italy.utils.sales_invoice_on_cancel",
			"erpnext.stock.package_shipping.revert_shipped",
		],
		"on_trash": "erpnext.regional.check_deletion_permission",
	},
	"Purchase Invoice": {
		"before_validate": "erpnext.accounts.invoice_payment_route.capture_source_history",
		"before_submit": "erpnext.accounts.supplier_requisites_validation.validate_before_submit",
		"validate": [
			"erpnext.buying.recurring_purchase.validate_invoice",
			"erpnext.buying.procurement_document_details.sync_supplier_vat",
			"erpnext.regional.united_arab_emirates.utils.update_grand_total_for_rcm",
			"erpnext.regional.united_arab_emirates.utils.validate_returns",
			"erpnext.buying.procurement_automation.set_purchase_invoice_external_payment_details",
			"erpnext.buying.order_justification.validate",
		],
		"after_insert": [
			"erpnext.projects.task_activity.log_linked_document_creation",
			"erpnext.buying.supplier_invoice_upload.finalize_purchase_invoice_attachment",
		],
		"on_submit": [
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
		],
		"on_cancel": "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
	},
	"Payment Request": {
		"before_validate": [
			"erpnext.accounts.payment_request_approval.prepare_approval",
			"erpnext.accounts.invoice_payment_route.capture_source_history",
			"erpnext.accounts.supplier_requisites_validation.inherit_manual_confirmation",
		],
		"before_submit": "erpnext.accounts.supplier_requisites_validation.validate_before_submit",
		"validate": [
			"erpnext.buying.procurement_document_details.sync_supplier_vat",
			"erpnext.accounts.payment_procurement_route.set_procurement_approval_route",
			"erpnext.accounts.payment_workflow_reason.validate_required_reason",
			"erpnext.projects.task_payments.set_payment_request_task",
			"erpnext.projects.task_payments.validate_payment_request_short_description",
			"erpnext.buying.order_justification.validate",
		],
		"on_change": [
			"erpnext.accounts.payment_workflow_automation.sync_payment_request_assignment",
			"erpnext.accounts.payment_fiscal_receipt.sync_payment_request_receipt",
			"erpnext.projects.task_payments.sync_payment_request_task_summary",
		],
		"after_insert": "erpnext.projects.task_activity.log_linked_document_creation",
		"after_delete": "erpnext.projects.task_payments.sync_payment_request_task_summary",
	},
	"Material Request": {
		"after_insert": [
			"erpnext.projects.task_activity.log_linked_document_creation",
			"erpnext.buying.procurement_automation.sync_procurement_document_participants",
		],
		"validate": [
			"erpnext.buying.procurement_automation.validate_material_request_purchase_receipts",
			"erpnext.buying.order_justification.validate",
			"erpnext.selling.doctype.sales_order.production_route.validate_material_request",
		],
		"on_submit": [
			"erpnext.buying.procurement_automation.on_material_request_submit",
			"erpnext.buying.procurement_automation.sync_procurement_stage_assignment",
		],
		"on_cancel": [
			"erpnext.buying.procurement_automation.sync_procurement_stage_assignment",
			"erpnext.buying.procurement_automation.sync_procurement_document_completion",
		],
	},
	"Purchase Order": {
		"validate": "erpnext.buying.procurement_document_details.sync_order_details",
		"after_insert": "erpnext.buying.procurement_automation.on_purchase_order_insert",
		"on_cancel": "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
	},
	"Buying Settings": {
		"validate": "erpnext.buying.procurement_final_approval.validate_final_approver_settings"
	},
	"Consolidated Purchase Order": {
		"on_update": "erpnext.buying.procurement_document_details.sync_order_details",
		"on_update_after_submit": "erpnext.buying.procurement_document_details.sync_order_details",
		"after_insert": [
			"erpnext.buying.procurement_automation.sync_procurement_document_participants",
			"erpnext.buying.procurement_automation.sync_procurement_stage_assignment",
		],
		"validate": [
			"erpnext.buying.procurement_workflow_reason.validate_required_reason",
			"erpnext.buying.procurement_final_approval.capture_final_approvers",
			"erpnext.buying.order_justification.validate",
		],
		# Manage buyer ToDos and send approval-stage alerts without assigning
		# ToDos to the department head or the configured CEO approvers.
		"on_change": [
			"erpnext.buying.procurement_automation.sync_procurement_stage_assignment",
			"erpnext.buying.procurement_final_approval.record_creator_final_approval",
			"erpnext.buying.procurement_final_approval.sync_final_approval_assignments",
			"erpnext.buying.procurement_automation.sync_procurement_document_completion",
		],
		"on_cancel": "erpnext.buying.procurement_final_approval.close_final_approval_assignments",
	},
	"ToDo": {
		"validate": "erpnext.utilities.todo_reminder.reset_reminder",
		"after_insert": "erpnext.buying.procurement_automation.sync_current_assignees",
		"on_update": [
			"erpnext.buying.procurement_automation.sync_current_assignees",
			"erpnext.support.repair_units.sync_assignee",
			# an assignee always belongs to the chat of the record they are assigned to
			"erpnext.crm.chat_members.on_todo_change",
			"erpnext.projects.board.expected.on_todo_update",
		],
		"on_trash": "erpnext.buying.procurement_automation.sync_current_assignees",
	},
	"Task": {
		# Definition of Done drives completion; pauses close when the task is finished
		"validate": [
			"erpnext.projects.board.holds.validate_task",
			"erpnext.projects.board.dod.validate_task",
			"erpnext.projects.board.expenses.validate_task",
		],
		"on_update": [
			"erpnext.projects.task_payments.sync_task_hierarchy_summary",
			"erpnext.projects.board.dod.on_task_update",
			"erpnext.projects.board.work.stop_unless_in_progress",
			"erpnext.projects.board.expected.on_task_update",
			"erpnext.projects.board.holds.on_task_update",
			"erpnext.projects.page.project_board.project_board.publish_update",
		],
		"on_trash": "erpnext.projects.board.dod.on_task_trash",
		"after_delete": [
			"erpnext.projects.task_payments.sync_task_hierarchy_summary",
			"erpnext.projects.page.project_board.project_board.publish_update",
		],
	},
	"Purchase Receipt": {
		"on_trash": "erpnext.stock.doctype.package.package.unlink_packages_from_purchase_receipt",
		# not posted later than a shipment of its own serials
		"before_submit": "erpnext.stock.serial_receipt_guard.block_receipt_after_shipment",
		"on_submit": [
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
			"erpnext.stock.batch_posting.sync",
		],
		"before_cancel": "erpnext.stock.batch_posting.sync",
		"on_cancel": [
			"erpnext.stock.doctype.package.package.unlink_packages_from_purchase_receipt",
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
		],
		# demand mandatory additional attributes before the serials are generated after save
		"validate": [
			"erpnext.stock.additional_attributes.validate_purchase_receipt_attributes",
			"erpnext.buying.purchase_receipt_parcel.validate_parcel",
		],
	},
	"Serial and Batch Bundle": {
		# inward paths that never touch a Purchase Receipt Item: dialog, CSV import, scanner
		"on_submit": "erpnext.stock.additional_attributes.apply_bundle_attributes_to_serials",
		# a non-ASCII serial number cannot be encoded in a Code 128 barcode
		"validate": "erpnext.stock.serial_charset.validate_bundle_serial_nos",
	},
	# barcode-safe serial numbers: block non-Latin characters everywhere one is composed
	"Serial No": {
		"validate": [
			"erpnext.stock.serial_charset.validate_serial_no",
			"erpnext.stock.serial_manufacturer.set_serial_manufacturer",
		],
	},
	"Workstation": {
		"before_insert": "erpnext.manufacturing.fo.workstation.assign_barcode",
	},
	"Batch": {
		"onload": "erpnext.manufacturing.flow.returns.set_onload",
	},
	"Production Unit": {
		"onload": "erpnext.manufacturing.flow.returns.set_onload",
	},
	"Item": {
		"validate": [
			"erpnext.stock.serial_charset.validate_item_serial_series",
			"erpnext.technical_documentation.item_eskd.validate_item",
		],
		"on_update": [
			"erpnext.technical_documentation.bom_eskd.propagate_item",
			"erpnext.technical_documentation.item_eskd.sync_designation_rows",
		],
	},
	"Item Group": {"on_update": "erpnext.technical_documentation.bom_eskd.propagate_item_group"},
	"Item Attribute": {
		"validate": "erpnext.stock.serial_charset.validate_item_attribute_abbr",
	},
	"Serial Number Template": {
		"validate": "erpnext.stock.serial_charset.validate_serial_number_template",
	},
	"Quality Inspection Template": {
		"validate": "erpnext.stock.inspection_formula.validate_template_variables",
	},
	"Quality Inspection": {
		"on_submit": "erpnext.stock.doctype.serial_no.inspection.sync_inspection_status_on_submit",
		"on_cancel": "erpnext.stock.doctype.serial_no.inspection.clear_inspection_status_on_cancel",
	},
	"Payment Entry": {
		"before_validate": "erpnext.accounts.supplier_requisites_validation.inherit_manual_confirmation",
		"on_trash": "erpnext.regional.check_deletion_permission",
		"before_submit": [
			"erpnext.accounts.invoice_payment_route.validate_pending_requests",
			"erpnext.accounts.supplier_requisites_validation.validate_before_submit",
		],
		"validate": [
			"erpnext.accounts.payment_fiscal_receipt.validate_payment_entry_receipt",
			"erpnext.buying.procurement_document_details.sync_supplier_vat",
		],
		"before_update_after_submit": "erpnext.accounts.payment_fiscal_receipt.validate_payment_entry_receipt",
		"on_update": "erpnext.accounts.payment_fiscal_receipt.sync_payment_entry_receipt",
		"on_submit": [
			"erpnext.accounts.payment_fiscal_receipt.sync_payment_entry_receipt",
			"erpnext.projects.task_payments.sync_payment_entry_task_summaries",
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
		],
		"on_update_after_submit": [
			"erpnext.accounts.payment_fiscal_receipt.sync_payment_entry_receipt",
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
		],
		"on_cancel": [
			"erpnext.accounts.payment_fiscal_receipt.sync_payment_entry_receipt",
			"erpnext.projects.task_payments.sync_payment_entry_task_summaries",
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.sync_linked_consolidated_purchase_order_progress",
		],
	},
	"Address": {
		"validate": [
			"erpnext.regional.italy.utils.set_state_code",
		],
	},
	"Contact": {
		"on_trash": "erpnext.support.doctype.issue.issue.update_issue",
		"after_insert": "erpnext.telephony.doctype.call_log.call_log.link_existing_conversations",
		"validate": ["erpnext.crm.utils.update_lead_phone_numbers"],
	},
	"Email Unsubscribe": {
		"after_insert": "erpnext.crm.doctype.email_campaign.email_campaign.unsubscribe_recipient"
	},
	"Integration Request": {
		"validate": "erpnext.accounts.doctype.payment_request.payment_request.validate_payment"
	},
	"Employee": {
		"validate": [
			"erpnext.hr.payroll_tax.warn_missing_certificate",
			"erpnext.hr.employee_identity.validate_tax_id",
			"erpnext.hr.salary_split.set_card_amount",
			"erpnext.hr.average_pay.validate_opening_earnings",
			"erpnext.hr.insurance_ledger.validate_insurance_months",
			"erpnext.hr.salary_split.restrict_salary_editing",
			"erpnext.hr.kp_classifier.validate_kp_profession",
			"erpnext.crm.notification_channels.set_on_employee",
		],
		"on_update": [
			"erpnext.hr.employee_period.clear_attendance_after_relieving",
			"erpnext.hr.salary_split.sync_salary_structure_assignment",
			"erpnext.hr.salary_advance.reschedule_deductions_on_relieving",
		],
	},
	"Salary Slip": {
		"validate": "erpnext.hr.salary_split.apply_cash_split",
	},
	"Attendance": {
		"validate": "erpnext.hr.employee_period.validate_attendance_period",
	},
}

# function should expect the variable and doc as arguments
naming_series_variables_list = ["FY", "TFY", "ABBR", "MM", "DD", "YY", "YYYY", "JJJ", "WW"]
naming_series_variables = {
	variable: "erpnext.accounts.utils.parse_naming_series_variable"
	for variable in naming_series_variables_list
}

# On cancel event Payment Entry will be exempted and all linked submittable doctype will get cancelled.
# to maintain data integrity we exempted payment entry. it will un-link when sales invoice get cancelled.
# if payment entry not in auto cancel exempted doctypes it will cancel payment entry.
auto_cancel_exempted_doctypes = [
	"Payment Entry",
]

# Scanner / workplace runtime state lives in Redis, not in the DB, so a bare
# frappe.clear_cache() (Employee.on_update calls one on every save) deletes every site key
# and drops an operator mid-package. These keys are runtime session data, never a cache of
# something re-derivable, so they must survive a cache clear.
persistent_cache_keys = [
	"scanner_state:*",
	"scanner_last_active:*",
	"otdr_state:*",
]

scheduler_events = {
	"cron": {
		"0/5 * * * *": [
			"erpnext.devices.doctype.scanner.scanner_api.expire_scanner_sessions",
			"erpnext.correspondence.mail_forward.sync_delivery_status",
			"erpnext.utilities.todo_reminder.send_due_reminders",
			"erpnext.access_control.sensitive_monitor.expire_unlocks",
			"erpnext.stock.transfer_receipts.repair_recent",
		],
		"0/15 * * * *": [
			"erpnext.manufacturing.doctype.bom_update_log.bom_update_log.resume_bom_cost_update_jobs",
			"erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.run_parallel_reposting",
			"erpnext.crm.chat_archive.reap_expired_restores",
			"erpnext.access_control.doctype.access_request.access_request.expire_access",
		],
		# Hourly but offset by 30 minutes
		"30 * * * *": [
			"erpnext.accounts.doctype.gl_entry.gl_entry.rename_gle_sle_docs",
		],
		# Daily but offset by 45 minutes
		"45 0 * * *": [],
		# Each Production Line sets its own plan and close-of-day times; the tick only checks
		# whether one of them has come round, so its interval is the timing precision.
		"*/15 * * * *": [
			"erpnext.manufacturing.doctype.production_line.production_line.run_schedule",
		],
	},
	"hourly": [
		"erpnext.crm.notification_channels.sync_all",
		"erpnext.projects.doctype.project.project.hourly_reminder",
		"erpnext.devices.doctype.scanner.scanner.cleanup_scan_logs",
		"erpnext.manufacturing.doctype.firmware_source.firmware_source.poll_sources",
		"erpnext.correspondence.doctype.mail_forward_settings.mail_forward_settings.sync_all_mailboxes",
		"erpnext.correspondence.mail_forward.check_forwarding_health",
	],
	"hourly_long": [],
	"hourly_maintenance": [
		"erpnext.crm.doctype.appointment.appointment.handle_expired_unverified_appointments",
		"erpnext.stock.doctype.repost_item_valuation.repost_item_valuation.repost_entries",
		"erpnext.utilities.bulk_transaction.retry",
		"erpnext.projects.doctype.project.project.collect_project_status",
		"erpnext.projects.doctype.project.project.project_status_update_reminder",
		"erpnext.erpnext_integrations.doctype.plaid_settings.plaid_settings.automatic_synchronization",
		"erpnext.utilities.doctype.video.video.update_youtube_data",
		"erpnext.accounts.doctype.bank_transaction_rule.bank_transaction_rule.scheduler_run_rule_evaluation",
	],
	"daily": [
		"erpnext.import_center.engine.purge_old_runs",
		"erpnext.devices.doctype.print_job.print_job.cleanup_old_print_jobs",
		"erpnext.crm.doctype.lead.lead.refresh_overdue_flags",
		"erpnext.crm.opportunity_rules.refresh_overdue_flags",
		"erpnext.crm.chat_archive.auto_archive_entity_chats",
		"erpnext.crm.chat_archive.auto_deep_archive",
		"erpnext.crm.chat_archive.purge_empty_threads",
		"erpnext.payroll_ua.doctype.salary_advance.salary_advance.create_monthly_advance",
		"erpnext.manufacturing.doctype.production_line.production_line.check_critical_stock",
	],
	"daily_long": [
		"erpnext.devices.doctype.otdr_measurement.otdr_measurement.cleanup_old_sor_files",
	],
	"daily_maintenance": [
		"erpnext.support.doctype.issue.issue.auto_close_tickets",
		"erpnext.crm.doctype.opportunity.opportunity.auto_close_opportunity",
		"erpnext.controllers.accounts_controller.update_invoice_status",
		"erpnext.accounts.doctype.fiscal_year.fiscal_year.auto_create_fiscal_year",
		"erpnext.stock.doctype.serial_no.serial_no.update_maintenance_status",
		"erpnext.buying.doctype.supplier_scorecard.supplier_scorecard.refresh_scorecards",
		"erpnext.setup.doctype.company.company.cache_companies_monthly_sales_history",
		"erpnext.assets.doctype.asset.asset.update_maintenance_status",
		"erpnext.assets.doctype.asset.asset.make_post_gl_entry",
		"erpnext.crm.doctype.contract.contract.update_status_for_contracts",
		"erpnext.projects.doctype.project.project.update_project_sales_billing",
		"erpnext.projects.doctype.project.project.send_project_status_email_to_users",
		"erpnext.quality_management.doctype.quality_review.quality_review.review",
		"erpnext.support.doctype.service_level_agreement.service_level_agreement.check_agreement_status",
		"erpnext.crm.doctype.email_campaign.email_campaign.send_email_to_leads_or_contacts",
		"erpnext.crm.doctype.email_campaign.email_campaign.set_email_campaign_status",
		"erpnext.selling.doctype.quotation.quotation.set_expired_status",
		"erpnext.buying.doctype.supplier_quotation.supplier_quotation.set_expired_status",
		"erpnext.accounts.doctype.process_statement_of_accounts.process_statement_of_accounts.send_auto_email",
		"erpnext.accounts.utils.auto_create_exchange_rate_revaluation_daily",
		"erpnext.accounts.utils.run_ledger_health_checks",
		"erpnext.assets.doctype.asset_maintenance_log.asset_maintenance_log.update_asset_maintenance_log_status",
		"erpnext.stock.reorder_item.reorder_item",
		"erpnext.accounts.doctype.process_subscription.process_subscription.create_subscription_process",
		"erpnext.setup.doctype.email_digest.email_digest.send",
		"erpnext.manufacturing.doctype.bom_update_tool.bom_update_tool.auto_update_latest_price_in_all_boms",
		"erpnext.crm.utils.open_leads_opportunities_based_on_todays_event",
		"erpnext.assets.doctype.asset.depreciation.post_depreciation_entries",
	],
	"weekly": [
		"erpnext.accounts.utils.auto_create_exchange_rate_revaluation_weekly",
		"erpnext.stock.doctype.stock_reposting_settings.stock_reposting_settings.repost_incorrect_valuation_entries",
	],
	"monthly_long": [
		"erpnext.accounts.deferred_revenue.process_deferred_accounting",
		"erpnext.accounts.utils.auto_create_exchange_rate_revaluation_monthly",
	],
}

email_brand_image = "assets/erpnext/images/erpnext-logo.jpg"

default_mail_footer = """
	<span>
		Sent via
		<a class="text-muted" href="https://frappe.io/erpnext?source=via_email_footer" target="_blank">
			ERPNext
		</a>
	</span>
"""

get_translated_dict = {("doctype", "Global Defaults"): "frappe.geo.country_info.get_translated_dict"}

bot_parsers = [
	"erpnext.utilities.bot.FindItemBot",
]

get_site_info = "erpnext.utilities.get_site_info"

payment_gateway_enabled = "erpnext.accounts.utils.create_payment_gateway_account"

communication_doctypes = ["Customer", "Supplier"]

advance_payment_receivable_doctypes = ["Sales Order"]
advance_payment_payable_doctypes = ["Purchase Order"]

invoice_doctypes = ["Sales Invoice", "Purchase Invoice"]

bank_reconciliation_doctypes = [
	"Payment Entry",
	"Journal Entry",
	"Purchase Invoice",
	"Sales Invoice",
]

accounting_dimension_doctypes = [
	"GL Entry",
	"Payment Ledger Entry",
	"Sales Invoice",
	"Purchase Invoice",
	"Payment Entry",
	"Asset",
	"Stock Entry",
	"Budget",
	"Delivery Note",
	"Sales Invoice Item",
	"Purchase Invoice Item",
	"Purchase Order Item",
	"Sales Order Item",
	"Journal Entry Account",
	"Journal Entry Template Account",
	"Material Request Item",
	"Delivery Note Item",
	"Purchase Receipt Item",
	"Stock Entry Detail",
	"Payment Entry Deduction",
	"Sales Taxes and Charges",
	"Purchase Taxes and Charges",
	"Shipping Rule",
	"Landed Cost Item",
	"Asset Value Adjustment",
	"Asset Repair",
	"Asset Capitalization",
	"Loyalty Program",
	"Stock Reconciliation",
	"POS Profile",
	"Opening Invoice Creation Tool",
	"Opening Invoice Creation Tool Item",
	"Subscription",
	"Subscription Plan",
	"POS Invoice",
	"POS Invoice Item",
	"Purchase Order",
	"Purchase Receipt",
	"Sales Order",
	"Subcontracting Order",
	"Subcontracting Order Item",
	"Subcontracting Receipt",
	"Subcontracting Receipt Item",
	"Account Closing Balance",
	"Supplier Quotation",
	"Supplier Quotation Item",
	"Payment Reconciliation",
	"Payment Reconciliation Allocation",
	"Payment Request",
	"Asset Movement Item",
	"Asset Depreciation Schedule",
	"Advance Taxes and Charges",
]

subscription_doctypes = ["Sales Invoice", "Purchase Invoice", "Payment Request", "POS Invoice"]

get_matching_queries = (
	"erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool.get_matching_queries"
)

get_amounts_not_reflected_in_system_for_bank_reconciliation_statement = "erpnext.accounts.report.bank_reconciliation_statement.bank_reconciliation_statement.get_amounts_not_reflected_in_system_for_bank_reconciliation_statement"

get_payment_entries_for_bank_clearance = (
	"erpnext.accounts.doctype.bank_clearance.bank_clearance.get_payment_entries_for_bank_clearance"
)

get_entries_for_bank_clearance_summary = "erpnext.accounts.report.bank_clearance_summary.bank_clearance_summary.get_entries_for_bank_clearance_summary"

get_entries_for_bank_reconciliation_statement = "erpnext.accounts.report.bank_reconciliation_statement.bank_reconciliation_statement.get_entries_for_bank_reconciliation_statement"

regional_overrides = {
	"France": {"erpnext.tests.test_regional.test_method": "erpnext.regional.france.utils.test_method"},
	"United Arab Emirates": {
		"erpnext.controllers.taxes_and_totals.update_itemised_tax_data": "erpnext.regional.united_arab_emirates.utils.update_itemised_tax_data",
		"erpnext.accounts.doctype.purchase_invoice.purchase_invoice.make_regional_gl_entries": "erpnext.regional.united_arab_emirates.utils.make_regional_gl_entries",
	},
	"Saudi Arabia": {
		"erpnext.controllers.taxes_and_totals.update_itemised_tax_data": "erpnext.regional.united_arab_emirates.utils.update_itemised_tax_data"
	},
	"Italy": {
		"erpnext.controllers.taxes_and_totals.update_itemised_tax_data": "erpnext.regional.italy.utils.update_itemised_tax_data",
		"erpnext.controllers.accounts_controller.validate_regional": "erpnext.regional.italy.utils.sales_invoice_validate",
	},
}
user_data_fields = [
	{
		"doctype": "Lead",
		"filter_by": "email_id",
		"redact_fields": ["phone", "mobile_no", "fax", "website", "lead_name"],
	},
	{
		"doctype": "Opportunity",
		"filter_by": "contact_email",
		"redact_fields": ["contact_mobile", "contact_display", "customer_name"],
	},
]


# ERPNext doctypes for Global Search
global_search_doctypes = {
	"Default": [
		{"doctype": "Customer", "index": 0},
		{"doctype": "Supplier", "index": 1},
		{"doctype": "Item", "index": 2},
		{"doctype": "Warehouse", "index": 3},
		{"doctype": "Account", "index": 4},
		{"doctype": "Employee", "index": 5},
		{"doctype": "BOM", "index": 6},
		{"doctype": "Sales Invoice", "index": 7},
		{"doctype": "Sales Order", "index": 8},
		{"doctype": "Quotation", "index": 9},
		{"doctype": "Work Order", "index": 10},
		{"doctype": "Purchase Order", "index": 11},
		{"doctype": "Purchase Receipt", "index": 12},
		{"doctype": "Purchase Invoice", "index": 13},
		{"doctype": "Delivery Note", "index": 14},
		{"doctype": "Stock Entry", "index": 15},
		{"doctype": "Material Request", "index": 16},
		{"doctype": "Delivery Trip", "index": 17},
		{"doctype": "Pick List", "index": 18},
		{"doctype": "Payment Entry", "index": 22},
		{"doctype": "Lead", "index": 23},
		{"doctype": "Opportunity", "index": 24},
		{"doctype": "Item Price", "index": 25},
		{"doctype": "Purchase Taxes and Charges Template", "index": 26},
		{"doctype": "Sales Taxes and Charges", "index": 27},
		{"doctype": "Asset", "index": 28},
		{"doctype": "Project", "index": 29},
		{"doctype": "Task", "index": 30},
		{"doctype": "Timesheet", "index": 31},
		{"doctype": "Issue", "index": 32},
		{"doctype": "Serial No", "index": 33},
		{"doctype": "Batch", "index": 34},
		{"doctype": "Branch", "index": 35},
		{"doctype": "Department", "index": 36},
		{"doctype": "Designation", "index": 38},
		{"doctype": "Maintenance Schedule", "index": 45},
		{"doctype": "Maintenance Visit", "index": 46},
		{"doctype": "Warranty Claim", "index": 47},
	],
}

ignore_links_on_delete = [
	"Tax Withholding Entry",
	"ESKD Designation Item",
]

additional_timeline_content = {"*": ["erpnext.telephony.doctype.call_log.call_log.get_linked_call_logs"]}


extend_bootinfo = [
	"erpnext.support.doctype.service_level_agreement.service_level_agreement.add_sla_doctypes",
	"erpnext.startup.boot.bootinfo",
	"erpnext.startup.instance_env.add_instance_env",
	"erpnext.crm.whatsapp_access.boot_session",
	"erpnext.access_control.impersonation.boot_view",
	"erpnext.access_control.sidebar_menu.boot_session",
	"erpnext.access_control.sensitive.boot",
	"erpnext.access_control.sidebar.hide_module_sidebar",
]


default_log_clearing_doctypes = {
	"Repost Item Valuation": 60,
}

export_python_type_annotations = True

fields_for_group_similar_items = ["qty", "amount"]

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
ignore_translatable_strings_from = ["frappe"]
repost_allowed_doctypes = [
	"Sales Invoice",
	"Purchase Invoice",
	"Journal Entry",
	"Payment Entry",
	"Purchase Receipt",
]
