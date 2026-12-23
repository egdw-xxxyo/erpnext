"""Idempotent setup script for custom fields and workflows. Safe to re-run on every deploy.

Run via: docker compose exec -T backend bench --site frontend execute erpnext.patches.setup_custom_fields.execute
Or via bench console and calling execute() manually.
"""

import json
from functools import reduce

import frappe

from erpnext.crm.lead_rules import ENGAGEMENT_CHANNELS
from erpnext.stock.responsible_employee import (
	RESPONSIBLE_EMPLOYEE_DIMENSION,
	RESPONSIBLE_EMPLOYEE_FIELD,
)


def execute():
	setup_service_repair_fields()
	setup_recurring_purchase_fields()
	setup_invoice_payment_routes()
	setup_procurement_item_likes()
	setup_company_requisites()
	setup_supplier_item_matching()
	setup_procurement_document_details()
	setup_todo_deadline()
	setup_workday_window()
	setup_sidebar_item_roles()
	setup_payment_instruction_list_link()
	create_workflow_states()
	create_workflow_actions()
	create_workflow()
	create_custom_fields_on_item()
	create_item_specification_tab()
	create_eskd_item_fields()
	create_eskd_item_group_fields()
	create_eskd_bom_fields()
	create_custom_fields_on_pr_item()
	create_custom_fields_on_pr()
	create_custom_field_on_qi()
	create_custom_field_on_qi_template()
	create_custom_field_on_serial_no()
	create_scan_field_on_serial_batch_bundle()
	create_spool_lineage_fields()
	create_production_unit_fields()
	setup_fo_stage_flow()
	create_consumption_source_fields()
	create_unit_route_fields()
	remove_flight_test_status_from_serial_no()
	create_additional_attributes_on_serial_no()
	create_additional_attributes_on_item()
	create_additional_attributes_on_intake()
	seed_firmware_additional_attribute()
	seed_packing_additional_attribute()
	add_serial_attributes_shortcut()
	create_firmware_fields()
	add_firmware_flashing_shortcut()
	create_custom_fields_on_work_order()
	create_production_tabs()
	create_custom_fields_on_employee()
	create_company_access_marker()
	create_ai_helper_user_fields()
	create_salary_split_fields()
	create_salary_tax_components()
	sort_quality_inspections_newest_first()
	create_disability_fields()
	create_average_pay_fields()
	create_identity_fields()
	create_employee_overview_photo_field()
	create_employee_subordinates_fields()
	create_employee_documents_fields()
	hide_employee_overview_fields()
	set_employee_overview_properties()
	create_designation_name_en_fields()
	backfill_employee_designation_name_en()
	create_department_name_en_fields()
	backfill_employee_department_name_en()
	create_employee_kp_fields()
	arrange_employee_overview_fields()
	setup_hr_manager_org_permissions()
	remove_label_templates_from_employee()
	remove_label_templates_from_workplace()
	create_custom_fields_on_so()
	create_custom_fields_on_so_item()
	create_custom_field_on_pallet()
	create_custom_field_on_bpak_template()
	create_custom_fields_on_opportunity()
	create_custom_fields_on_quotation()
	create_custom_fields_on_quotation_item()
	create_custom_fields_on_quotation_process()
	create_quotation_approval_workflow()
	setup_quotation_approval_permissions()
	create_custom_fields_on_whatsapp_message()
	create_custom_fields_on_whatsapp_profiles()
	setup_whatsapp_user_role()
	create_military_unit_fields()
	create_call_sign_fields()
	create_client_base_fields()
	create_customer_prospect_link()
	setup_lead_sources()
	setup_lead_permissions()
	setup_lead_next_action_notification()
	setup_lead_field_properties()
	allow_repeat_leads_from_one_contact()
	create_engagement_channel_detail_field()
	setup_engagement_channel_details()
	setup_lead_channel_properties()
	create_lead_expense_fields()
	create_custom_fields_on_opportunity_process()
	setup_opportunity_field_properties()
	set_v16_ported_properties()
	create_v16_ported_fields()
	create_commercial_offer_company_fields()
	arrange_lead_fields()
	setup_chat_manager_role()
	restore_standard_navbar_items()
	create_responsible_employee_dimension()
	setup_group_access_fields()
	setup_group_access_role()
	setup_access_manager_role()
	setup_project_access_permissions()
	setup_serial_no_write_for_stock_user()
	create_callmebot_fields()
	setup_callmebot_default_settings()
	setup_employee_notification_channels()
	setup_payroll_ua_workspace_card()
	setup_payroll_tax_accounts()
	setup_procurement_custom_fields()
	allow_warehouse_rename()
	setup_view_log_list()
	setup_access_log_list()
	setup_permission_log_list()
	setup_activity_log_list()
	open_colleague_employee_links()
	make_user_images_public()
	remove_retired_pages()
	create_project_board_fields()
	frappe.db.commit()
	print(
		"Setup complete: PR workflow, custom fields on Item, PR Item, Quality Inspection, Work Order, Sales Order attachments"
	)


def setup_service_repair_fields():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	had_request_type = frappe.db.exists("Custom Field", "Issue-custom_request_type")
	create_custom_fields(
		{
			"Assignment Rule": [
				{
					"fieldname": "custom_repair_assignee_role",
					"label": "Repair Assignee Role",
					"fieldtype": "Link",
					"options": "Role",
					"insert_after": "rule",
					"depends_on": "eval:doc.document_type == 'Repair Unit' && ['Round Robin', 'Load Balancing'].includes(doc.rule)",
					"description": "Assign received repair cards to enabled users with this role and repair access.",
				},
			],
			"ToDo": [
				{
					"fieldname": "custom_repair_managed",
					"label": "Managed by Repair",
					"fieldtype": "Check",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "status",
				},
			],
			"Issue": [
				{
					"fieldname": "custom_repair_delivery_column",
					"fieldtype": "Column Break",
					"insert_after": "custom_repair_delivery_details",
				},
				{
					"fieldname": "custom_request_references_section",
					"label": "Related Documents",
					"fieldtype": "Section Break",
					"insert_after": "custom_repair_return_address",
				},
				{
					"fieldname": "custom_repair_products_section",
					"label": "Products for Repair",
					"fieldtype": "Section Break",
					"insert_after": "custom_repair_sales_order",
					"depends_on": "custom_service_repair",
				},
				{
					"fieldname": "custom_support_user",
					"label": "Responsible Support",
					"fieldtype": "Link",
					"options": "User",
					"default": "__user",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "military_unit",
					"in_standard_filter": 1,
				},
				{
					"fieldname": "custom_request_type",
					"label": "Support Request Type",
					"fieldtype": "Select",
					"options": "General Request\nProduct Repair",
					"default": "General Request",
					"reqd": 1,
					"insert_after": "subject",
					"in_standard_filter": 1,
				},
				{
					"fieldname": "custom_contact_details_section",
					"label": "Contact Details",
					"fieldtype": "Section Break",
					"insert_after": "issue_split_from",
				},
				{
					"fieldname": "custom_repair_contact_details",
					"label": "Contact Details",
					"fieldtype": "HTML",
					"insert_after": "contact",
					"depends_on": "",
				},
				{
					"fieldname": "custom_repair_route_section",
					"fieldtype": "Section Break",
					"insert_after": "",
					"depends_on": "custom_service_repair",
				},
				{
					"fieldname": "custom_service_repair",
					"label": "Product Repair",
					"fieldtype": "Check",
					"insert_after": "subject",
					"hidden": 1,
				},
				{
					"fieldname": "custom_repair_section",
					"label": "Delivery Details",
					"fieldtype": "Section Break",
					"insert_after": "customer_name",
					"depends_on": "custom_service_repair",
				},
				{
					"fieldname": "custom_repair_route",
					"label": "Repair Route",
					"fieldtype": "HTML",
					"insert_after": "custom_repair_route_section",
				},
				{
					"fieldname": "custom_repair_order",
					"label": "Repair Order",
					"fieldtype": "Link",
					"options": "Repair Order",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "custom_repair_section",
					"hidden": 1,
				},
				{
					"fieldname": "custom_repair_delivery_type",
					"label": "Inbound Delivery Type",
					"fieldtype": "Select",
					"options": "\nNova Poshta\nUkrposhta\nTaxi\nSelf Pickup\nOther",
					"insert_after": "custom_repair_order",
				},
				{
					"fieldname": "custom_repair_waybill",
					"label": "Inbound Waybill",
					"fieldtype": "Data",
					"insert_after": "custom_repair_delivery_type",
					"depends_on": "eval:['Nova Poshta', 'Ukrposhta'].includes(doc.custom_repair_delivery_type) || (!doc.custom_repair_delivery_type && doc.custom_repair_waybill)",
				},
				{
					"fieldname": "custom_repair_delivery_details",
					"label": "Inbound Delivery Details",
					"fieldtype": "Small Text",
					"insert_after": "custom_repair_waybill",
					"depends_on": "eval:doc.custom_repair_delivery_type && !['Nova Poshta', 'Ukrposhta'].includes(doc.custom_repair_delivery_type)",
				},
				{
					"fieldname": "custom_repair_return_address",
					"label": "Return Address",
					"fieldtype": "Small Text",
					"insert_after": "custom_repair_delivery_details",
				},
				{
					"fieldname": "custom_repair_sales_order",
					"label": "Sales Order",
					"fieldtype": "Link",
					"options": "Sales Order",
					"insert_after": "custom_repair_return_address",
					"depends_on": "custom_service_repair",
				},
				{
					"fieldname": "custom_repair_items",
					"label": "Products for Repair",
					"fieldtype": "Table",
					"options": "Service Request Item",
					"insert_after": "custom_repair_sales_order",
					"description": "One row per physical unit. Describe the fault separately for each unit.",
				},
				{
					"fieldname": "custom_repair_shipments",
					"label": "Repair Shipments",
					"fieldtype": "Table",
					"options": "Repair Shipment",
					"read_only": 1,
					"insert_after": "custom_repair_items",
				},
			],
			"Stock Entry": [
				{
					"fieldname": "custom_repair_unit",
					"label": "Repair Unit",
					"fieldtype": "Link",
					"options": "Repair Unit",
					"insert_after": "stock_entry_type",
					"read_only": 1,
					"no_copy": 1,
				},
				{
					"fieldname": "custom_repair_order",
					"label": "Repair Order",
					"fieldtype": "Link",
					"options": "Repair Order",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "stock_entry_type",
				},
				{
					"fieldname": "custom_repair_action",
					"label": "Repair Action",
					"fieldtype": "Data",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "custom_repair_order",
				},
				{
					"fieldname": "custom_repair_data",
					"label": "Repair Movement Data",
					"fieldtype": "Long Text",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "custom_repair_action",
				},
			],
			"Stock Entry Detail": [
				{
					"fieldname": "custom_repair_unit",
					"label": "Repair Unit",
					"fieldtype": "Link",
					"options": "Repair Unit",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "item_code",
				},
			],
		}
	)

	# Move stock fields with a Property Setter rather than rewriting Issue JSON.
	frappe.make_property_setter(
		{
			"doctype": "Assignment Rule",
			"fieldname": "users",
			"property": "mandatory_depends_on",
			"value": "eval:['Round Robin', 'Load Balancing'].includes(doc.rule) && !doc.custom_repair_assignee_role",
			"property_type": "Code",
		},
		validate_fields_for_doctype=False,
	)
	current = [df.fieldname for df in frappe.get_meta("Issue", cached=False).fields]
	# Keep company in its original additional-info location.
	header = [
		"subject_section",
		"naming_series",
		"subject",
		"custom_request_type",
		"customer",
		"military_unit",
		"custom_support_user",
		"cb00",
		"status",
		"priority",
		"issue_type",
		"contact",
		"custom_service_repair",
		"custom_contact_details_section",
		"custom_repair_contact_details",
	]
	route_fields = ["custom_repair_route_section", "custom_repair_route"]
	repair_fields = [
		"custom_request_references_section",
		"custom_repair_sales_order",
		"lead",
		"custom_repair_section",
		"custom_repair_order",
		"custom_repair_delivery_type",
		"custom_repair_waybill",
		"custom_repair_delivery_details",
		"custom_repair_delivery_column",
		"custom_repair_return_address",
		"custom_repair_products_section",
		"custom_repair_items",
		"custom_repair_shipments",
	]
	preferred = route_fields + header + repair_fields
	arranged = [name for name in preferred if name in current] + [
		name for name in current if name not in preferred
	]
	# Secondary identity fields belong in the existing additional-info section.
	for name in ("raised_by", "customer_name", "issue_split_from"):
		arranged = _move_field_after(arranged, (name, "additional_info"))
	arranged = _move_field_after(arranged, ("company", "project"))
	frappe.make_property_setter(
		{
			"doctype": "Issue",
			"fieldname": "email_account",
			"property": "hidden",
			"value": "1",
			"property_type": "Check",
		},
		validate_fields_for_doctype=False,
	)
	if arranged != current:
		frappe.make_property_setter(
			{
				"doctype": "Issue",
				"doctype_or_field": "DocType",
				"property": "field_order",
				"value": json.dumps(arranged),
				"property_type": "Data",
			},
			validate_fields_for_doctype=False,
		)
		frappe.clear_cache(doctype="Issue")
	if not had_request_type:
		frappe.db.sql(
			"""update `tabIssue` set custom_request_type =
			case when custom_service_repair = 1 then 'Product Repair' else 'General Request' end"""
		)
	frappe.db.sql(
		"""update `tabIssue` set custom_support_user = owner
		where custom_support_user is null or custom_support_user = ''"""
	)
	from erpnext.support.repair_access import setup as setup_repair_access

	setup_repair_access()


def setup_recurring_purchase_fields():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Purchase Invoice": [
				{
					"fieldname": "custom_recurring_purchase",
					"label": "Recurring Purchase",
					"fieldtype": "Link",
					"options": "Recurring Purchase",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "supplier",
					"search_index": 1,
				},
				{
					"fieldname": "custom_recurring_invoice_pdf",
					"label": "Supplier Invoice File",
					"fieldtype": "Attach",
					"insert_after": "custom_recurring_purchase",
					"no_copy": 1,
					"depends_on": "eval:!doc.custom_consolidated_purchase_order",
				},
			]
		}
	)


def setup_invoice_payment_routes():
	fields = []
	for doctype, after in (
		("Purchase Invoice", "custom_supplier_invoice_files_html"),
		("Payment Request", "custom_procurement_approved"),
	):
		fields.extend(
			[
				{
					"dt": doctype,
					"fieldname": "custom_payment_route_section",
					"fieldtype": "Section Break",
					"insert_after": after,
				},
				{
					"dt": doctype,
					"fieldname": "custom_payment_route_html",
					"label": "Approval Route",
					"fieldtype": "HTML",
					"insert_after": "custom_payment_route_section",
				},
				{
					"dt": doctype,
					"fieldname": "custom_payment_route_snapshot",
					"label": "Payment Approval History",
					"fieldtype": "Long Text",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "custom_payment_route_html",
				},
			]
		)
	for name, label, fieldtype, options in (
		("custom_payment_dynamic_approval", "Invoice Approval Route", "Check", None),
		("custom_payment_ceo_threshold", "CEO Approval Threshold", "Currency", None),
		("custom_payment_ceo_approvers", "Recorded CEO Approvers", "Long Text", None),
		("custom_payment_ceo_votes", "Recorded CEO Approvals", "Long Text", None),
		("custom_payment_ceo_automatic", "Automatic CEO Approval", "Check", None),
		("custom_payment_department_approved_by", "Department Approval By", "Link", "User"),
		("custom_payment_treasury_approved_by", "Treasury Approval By", "Link", "User"),
	):
		fields.append(
			{
				"dt": "Payment Request",
				"fieldname": name,
				"label": label,
				"fieldtype": fieldtype,
				"options": options,
				"hidden": 1,
				"read_only": 1,
				"no_copy": 1,
				"allow_on_submit": 1,
				"insert_after": "custom_payment_route_snapshot",
			}
		)
	_create_custom_fields(fields)
	# Move the route out of PDF validation on sites where it was already created.
	for doctype in ("Purchase Invoice", "Payment Request"):
		route_field = frappe.get_doc("Custom Field", f"{doctype}-custom_payment_route_html")
		if route_field.insert_after != "custom_payment_route_section":
			route_field.insert_after = "custom_payment_route_section"
			route_field.save(ignore_permissions=True)


def setup_procurement_item_likes():
	_create_custom_fields(
		[
			{
				"dt": "Consolidated Purchase Order Item",
				"fieldname": "custom_item_liked",
				"label": "Liked",
				"fieldtype": "Check",
				"insert_after": "item_code",
				"default": "0",
				"hidden": 1,
				"allow_on_submit": 1,
				"no_copy": 1,
			}
		]
	)


def setup_company_requisites():
	_create_custom_fields(
		[
			{
				"dt": "Company",
				"fieldname": "custom_edrpou",
				"label": "EDRPOU Code",
				"fieldtype": "Data",
				"insert_after": "tax_id",
			}
		]
	)


def setup_supplier_item_matching():
	"""Only add metadata; never save procurement documents or backfill assignments."""
	_create_custom_fields(
		[
			{
				"dt": "Item Supplier",
				"fieldname": "custom_supplier_item_name",
				"label": "Supplier Item Name",
				"fieldtype": "Data",
				"insert_after": "supplier_part_no",
				"in_list_view": 1,
			}
		]
	)


def setup_payment_instruction_list_link():
	"""Store the linked instruction URL so Payment Request lists can open it directly."""
	_create_custom_fields(
		[
			{
				"dt": "Payment Request",
				"fieldname": "custom_payment_instruction_url",
				"fieldtype": "Data",
				"label": "Payment Instruction URL",
				"insert_after": "custom_fiscal_receipt_status",
				"read_only": 1,
				"hidden": 1,
				"no_copy": 1,
			},
		]
	)
	frappe.clear_cache(doctype="Payment Request")

	from erpnext.accounts.payment_fiscal_receipt import sync_existing_fiscal_receipt_statuses

	sync_existing_fiscal_receipt_statuses()


def setup_sidebar_item_roles():
	_create_custom_fields(
		[
			{
				"dt": "Workspace Sidebar Item",
				"fieldname": "visible_roles",
				"fieldtype": "Small Text",
				"label": "Visible To Roles",
				"description": "Comma-separated roles; empty = everyone. Set in the sidebar editor.",
				"insert_after": "link_to",
				"read_only": 1,
			},
			{
				"dt": "Workspace Sidebar Item",
				"fieldname": "icon_color",
				"fieldtype": "Data",
				"label": "Icon Color",
				"insert_after": "icon",
				"read_only": 1,
			},
		]
	)


def setup_workday_window():
	_create_custom_fields(
		[
			{
				"dt": "HR Settings",
				"fieldname": "custom_workday_start",
				"fieldtype": "Time",
				"label": "Workday Starts",
				"default": "09:00:00",
				"insert_after": "standard_working_hours",
				"description": "Used when the employee has no shift: Project Board shows time outside this window as non-working.",
			},
			{
				"dt": "HR Settings",
				"fieldname": "custom_workday_end",
				"fieldtype": "Time",
				"label": "Workday Ends",
				"default": "18:00:00",
				"insert_after": "custom_workday_start",
			},
		]
	)


def setup_todo_deadline():
	from erpnext.utilities.todo import upgrade_overdue_filters, upgrade_today_filters

	_create_custom_fields(
		[
			{
				"dt": "ToDo",
				"fieldname": "deadline",
				"fieldtype": "Datetime",
				"label": "Deadline",
				"insert_after": "date",
				"allow_in_quick_entry": 1,
				"in_list_view": 1,
			},
			{
				"dt": "ToDo",
				"fieldname": "remind_at",
				"fieldtype": "Datetime",
				"label": "Remind At",
				"insert_after": "deadline",
				"allow_in_quick_entry": 1,
			},
			{
				"dt": "ToDo",
				"fieldname": "reminder_sent",
				"fieldtype": "Check",
				"label": "Reminder Sent",
				"insert_after": "remind_at",
				"hidden": 1,
				"read_only": 1,
				"no_copy": 1,
			},
		]
	)
	if frappe.get_meta("ToDo").get_field("date").label != "Assignment Date":
		frappe.make_property_setter(
			{
				"doctype": "ToDo",
				"fieldname": "date",
				"property": "label",
				"value": "Assignment Date",
				"property_type": "Data",
			},
			validate_fields_for_doctype=False,
		)
	if frappe.get_meta("ToDo").get_field("priority").default != "Low":
		frappe.make_property_setter(
			{
				"doctype": "ToDo",
				"fieldname": "priority",
				"property": "default",
				"value": "Low",
				"property_type": "Data",
			},
			validate_fields_for_doctype=False,
		)
	frappe.clear_cache(doctype="ToDo")
	upgrade_today_filters()
	upgrade_overdue_filters()


def setup_procurement_custom_fields():
	from erpnext.setup.procurement_workflow_setup import sync_procurement_custom_fields

	sync_procurement_custom_fields()


def create_workflow_states():
	states = [
		{"workflow_state_name": "Чернетка", "style": "Primary"},
		{"workflow_state_name": "На перевірці", "style": "Warning"},
		{"workflow_state_name": "На затвердженні", "style": "Info"},
		{"workflow_state_name": "Проведено", "style": "Success"},
	]
	for s in states:
		if not frappe.db.exists("Workflow State", s["workflow_state_name"]):
			doc = frappe.get_doc(
				{
					"doctype": "Workflow State",
					"workflow_state_name": s["workflow_state_name"],
					"style": s["style"],
				}
			)
			doc.insert(ignore_permissions=True)
			print(f"  Created Workflow State: {s['workflow_state_name']}")
		else:
			print(f"  Workflow State exists: {s['workflow_state_name']}")


def create_workflow_actions():
	actions = [
		"На перевірку",
		"Якість підтверджено",
		"Повернути",
		"Провести",
		"Повернути на перевірку",
	]
	for action_name in actions:
		if not frappe.db.exists("Workflow Action Master", action_name):
			doc = frappe.get_doc(
				{
					"doctype": "Workflow Action Master",
					"workflow_action_name": action_name,
				}
			)
			doc.insert(ignore_permissions=True)
			print(f"  Created Workflow Action: {action_name}")
		else:
			print(f"  Workflow Action exists: {action_name}")


def create_workflow():
	workflow_name = "Purchase Receipt QC Workflow"
	workflow_config = {
		"doctype": "Workflow",
		"workflow_name": workflow_name,
		"document_type": "Purchase Receipt",
		"is_active": 1,
		"override_status": 0,
		"send_email_alert": 0,
		"states": [
			{
				"state": "Чернетка",
				"doc_status": "0",
				"allow_edit": "Stock User",
				"is_optional_state": 0,
			},
			{
				"state": "На перевірці",
				"doc_status": "0",
				"allow_edit": "Quality Manager",
				"is_optional_state": 0,
			},
			{
				"state": "На затвердженні",
				"doc_status": "0",
				"allow_edit": "Stock Manager",
				"is_optional_state": 0,
			},
			{
				"state": "Проведено",
				"doc_status": "1",
				"allow_edit": "Stock Manager",
				"is_optional_state": 0,
			},
		],
		"transitions": [
			{
				"state": "Чернетка",
				"action": "На перевірку",
				"next_state": "На перевірці",
				"allowed": "Stock User",
				"allow_self_approval": 1,
			},
			{
				"state": "На перевірці",
				"action": "Якість підтверджено",
				"next_state": "На затвердженні",
				"allowed": "Quality Manager",
				"allow_self_approval": 1,
			},
			{
				"state": "На перевірці",
				"action": "Повернути",
				"next_state": "Чернетка",
				"allowed": "Quality Manager",
				"allow_self_approval": 1,
			},
			{
				"state": "На затвердженні",
				"action": "Провести",
				"next_state": "Проведено",
				"allowed": "Stock Manager",
				"allow_self_approval": 1,
			},
			{
				"state": "На затвердженні",
				"action": "Повернути на перевірку",
				"next_state": "На перевірці",
				"allowed": "Stock Manager",
				"allow_self_approval": 1,
			},
		],
	}

	if frappe.db.exists("Workflow", workflow_name):
		doc = frappe.get_doc("Workflow", workflow_name)
		for fieldname in ("document_type", "is_active", "override_status", "send_email_alert"):
			doc.set(fieldname, workflow_config[fieldname])
		doc.set("states", [])
		doc.set("transitions", [])
		for state in workflow_config["states"]:
			doc.append("states", state)
		for transition in workflow_config["transitions"]:
			doc.append("transitions", transition)
		doc.save(ignore_permissions=True)
		print(f"  Updated Workflow: {workflow_name}")
		return

	doc = frappe.get_doc(workflow_config)
	doc.insert(ignore_permissions=True)
	print(f"  Created Workflow: {workflow_name}")


def create_custom_fields_on_item():
	# Remove old fields from previous iterations
	for old_field in [
		"battery_specs_section",
		"battery_capacity",
		"battery_voltage",
		"cell_type",
		"custom_шифр",
		"item_qc_profile",
		"item_specification",
		"label_template",
		"specification",
		"requires_incoming_qc",
		"specification_number_template",
		"specification_product_type",
	]:
		old_cf = frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": old_field})
		if old_cf:
			frappe.delete_doc("Custom Field", old_cf, force=True)
			print(f"  Removed old Custom Field: Item.{old_field}")


ESKD_KIND_PART = "Part or Assembly Unit"
ESKD_KIND_PRODUCT = "Finished Product"
ESKD_KIND_PURCHASED = "Purchased, Standard, Material"
ESKD_KINDS = f"\n{ESKD_KIND_PRODUCT}\n{ESKD_KIND_PART}\n{ESKD_KIND_PURCHASED}"
ESKD_SECTIONS = (
	"\nDocumentation\nComplexes\nAssembly Units\nParts\nStandard Products\nOther Products"
	"\nMaterials\nKits\nDo Not Print"
)


def create_eskd_item_fields():
	"""«Конструкторські дані» tab on Item (ТЗ ЄСКД, розділ 5). Logic: technical_documentation.item_eskd."""
	part_or_product = f'eval:["{ESKD_KIND_PART}", "{ESKD_KIND_PRODUCT}"].includes(doc.eskd_kind)'
	fields = [
		{
			"dt": "Item",
			"fieldname": "eskd_tab",
			"fieldtype": "Tab Break",
			"label": "Design Data",
			"insert_after": "label_templates",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_kind",
			"fieldtype": "Select",
			"label": "ESKD Item Kind",
			"options": ESKD_KINDS,
			"mandatory_depends_on": "eval:doc.__islocal",
			"description": "Not printed: defines where the section and designation come from",
			"insert_after": "eskd_tab",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_designation",
			"fieldtype": "Link",
			"label": "ESKD Designation",
			"options": "ESKD Designation",
			"depends_on": f'eval:doc.eskd_kind == "{ESKD_KIND_PART}"',
			"insert_after": "eskd_kind",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_spec",
			"fieldtype": "Link",
			"label": "Specification (Modification)",
			"options": "Product Modification",
			"depends_on": f'eval:doc.eskd_kind == "{ESKD_KIND_PRODUCT}"',
			"insert_after": "eskd_designation",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_details_section",
			"fieldtype": "Section Break",
			"depends_on": "eval:doc.eskd_kind",
			"insert_after": "eskd_spec",
		},
		{
			"dt": "Item",
			"fieldname": "specification_code",
			"fieldtype": "Data",
			"label": "Шифр",
			"read_only": 1,
			"in_list_view": 1,
			"depends_on": part_or_product,
			"description": "In specification: «Designation» column; in its own specification — the title block",
			"insert_after": "eskd_details_section",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_title",
			"fieldtype": "Data",
			"label": "Title per Drawing",
			"read_only": 1,
			"depends_on": part_or_product,
			"description": "In specification: «Name» column if Name for Specification is empty",
			"insert_after": "specification_code",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_tu",
			"fieldtype": "Data",
			"label": "Technical Specifications (TU)",
			"read_only": 1,
			"depends_on": f'eval:doc.eskd_kind == "{ESKD_KIND_PRODUCT}"',
			"insert_after": "eskd_title",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_details_column",
			"fieldtype": "Column Break",
			"insert_after": "eskd_tu",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_item_type",
			"fieldtype": "Data",
			"label": "ESKD Type",
			"read_only": 1,
			"depends_on": part_or_product,
			"description": "In specification: the section follows from the type",
			"insert_after": "eskd_details_column",
		},
		{
			"dt": "Item",
			"fieldname": "spec_title",
			"fieldtype": "Data",
			"label": "Name for Specification",
			"description": "In specification: «Name» column. For standard products — the size, e.g. М3Х10",
			"insert_after": "eskd_item_type",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_spec_section",
			"fieldtype": "Select",
			"label": "Specification Section",
			"options": ESKD_SECTIONS,
			"read_only": 1,
			"insert_after": "spec_title",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_standard_section",
			"fieldtype": "Section Break",
			"depends_on": f'eval:doc.eskd_kind == "{ESKD_KIND_PURCHASED}"',
			"insert_after": "eskd_spec_section",
		},
		{
			"dt": "Item",
			"fieldname": "spec_group_title",
			"fieldtype": "Autocomplete",
			"label": "Group Title in Specification",
			"description": "E.g. «Гвинт DIN912»",
			"insert_after": "eskd_standard_section",
		},
		{
			"dt": "Item",
			"fieldname": "eskd_standard_column",
			"fieldtype": "Column Break",
			"insert_after": "spec_group_title",
		},
		{
			"dt": "Item",
			"fieldname": "std_designation",
			"fieldtype": "Link",
			"label": "Standard Designation",
			"options": "ESKD Standard",
			"insert_after": "eskd_standard_column",
		},
		{
			"dt": "Item",
			"fieldname": "std_category",
			"fieldtype": "Data",
			"label": "Standard Category",
			"read_only": 1,
			"fetch_from": "std_designation.category",
			"insert_after": "std_designation",
		},
	]
	_create_custom_fields(fields)
	_sync_custom_field_properties(fields, ("insert_after", "depends_on", "description", "label"))

	shifr = frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": "specification_code"})
	if shifr and frappe.db.get_value("Custom Field", shifr, "fetch_from"):
		frappe.db.set_value("Custom Field", shifr, "fetch_from", None)
		frappe.clear_cache(doctype="Item")
		print("  Item.specification_code no longer fetched from Specification")

	search_fields = frappe.get_meta("Item").search_fields or ""
	if "specification_code" not in search_fields:
		frappe.make_property_setter(
			{
				"doctype": "Item",
				"doctype_or_field": "DocType",
				"property": "search_fields",
				"value": ",".join(filter(None, [search_fields, "specification_code"])),
				"property_type": "Data",
			},
			validate_fields_for_doctype=False,
		)


def create_eskd_item_group_fields():
	"""Item Group defaults inherited by items for the ESKD specification (ТЗ ЄСКД, розділ 5)."""
	fields = [
		{
			"dt": "Item Group",
			"fieldname": "eskd_section_break",
			"fieldtype": "Section Break",
			"label": "ESKD Specification",
			"collapsible": 1,
			"insert_after": "item_group_defaults",
		},
		{
			"dt": "Item Group",
			"fieldname": "eskd_default_kind",
			"fieldtype": "Select",
			"label": "Default ESKD Item Kind",
			"options": ESKD_KINDS,
			"description": "Empty — inherited from the parent group",
			"insert_after": "eskd_section_break",
		},
		{
			"dt": "Item Group",
			"fieldname": "eskd_spec_section",
			"fieldtype": "Select",
			"label": "Specification Section",
			"options": "\nStandard Products\nOther Products\nMaterials\nKits",
			"description": "Empty — inherited from the parent group",
			"insert_after": "eskd_default_kind",
		},
		{
			"dt": "Item Group",
			"fieldname": "eskd_not_in_spec",
			"fieldtype": "Check",
			"label": "Do Not Print in Specification",
			"description": "Glue, paint, solder, raw material of parts. Inherited by subgroups",
			"insert_after": "eskd_spec_section",
		},
		{
			"dt": "Item Group",
			"fieldname": "eskd_group_column",
			"fieldtype": "Column Break",
			"insert_after": "eskd_not_in_spec",
		},
		{
			"dt": "Item Group",
			"fieldname": "eskd_purpose",
			"fieldtype": "Data",
			"label": "Purpose in Specification",
			"description": "Groups rows in Standard and Other Products, e.g. «Кріпильні вироби». "
			"Empty — inherited, at the top — the group name",
			"insert_after": "eskd_group_column",
		},
		{
			"dt": "Item Group",
			"fieldname": "eskd_material_kind",
			"fieldtype": "Select",
			"label": "Material Kind",
			"options": "\nFerrous Metals\nMagnetoelectric and Ferrite Materials\nNon-Ferrous Metals"
			"\nCables and Wires\nPlastics\nPaper and Textile Materials\nTimber"
			"\nRubber and Leather Materials\nMineral, Ceramic and Glass Materials"
			"\nVarnishes, Paints and Chemicals\nOther Materials",
			"description": "Order of entries in «Materials» (GOST 2.106). Empty — inherited",
			"insert_after": "eskd_purpose",
		},
	]
	_create_custom_fields(fields)


def create_eskd_bom_fields():
	"""ESKD columns of BOM Item and the «Документація» table of BOM (ТЗ ЄСКД, розділ 5)."""
	fields = [
		{
			"dt": "BOM Item",
			"fieldname": "eskd_designation",
			"fieldtype": "Data",
			"label": "ESKD Designation",
			"read_only": 1,
			"in_list_view": 1,
			"allow_on_submit": 1,
			"fetch_from": "item_code.specification_code",
			"columns": 2,
			"insert_after": "item_code",
		},
		{
			"dt": "BOM Item",
			"fieldname": "eskd_section",
			"fieldtype": "Select",
			"label": "Section",
			"options": ESKD_SECTIONS,
			"in_list_view": 1,
			"allow_on_submit": 1,
			"columns": 1,
			"insert_after": "eskd_designation",
		},
		{
			"dt": "BOM Item",
			"fieldname": "eskd_section_manual",
			"fieldtype": "Check",
			"label": "Section Changed Manually",
			"read_only": 1,
			"allow_on_submit": 1,
			"insert_after": "eskd_section",
		},
		{
			"dt": "BOM Item",
			"fieldname": "spec_note",
			"fieldtype": "Data",
			"label": "Note in Specification",
			"allow_on_submit": 1,
			"insert_after": "eskd_section_manual",
		},
		{
			"dt": "BOM Item",
			"fieldname": "eskd_expand",
			"fieldtype": "Check",
			"label": "Expand in Specification",
			"description": "Print the components of this item's default BOM instead of the row",
			"allow_on_submit": 1,
			"insert_after": "spec_note",
		},
		{
			"dt": "BOM",
			"fieldname": "eskd_documents_section",
			"fieldtype": "Section Break",
			"label": "Documentation",
			"collapsible": 1,
			"insert_after": "items",
		},
		{
			"dt": "BOM",
			"fieldname": "eskd_documents",
			"fieldtype": "Table",
			"label": "Documentation",
			"options": "ESKD Spec Document",
			"allow_on_submit": 1,
			"insert_after": "eskd_documents_section",
		},
	]
	_create_custom_fields(fields)


def _sync_custom_field_properties(fields, properties):
	"""_create_custom_fields skips existing fields; carry changed link targets onto them."""
	for f in fields:
		name = frappe.db.exists("Custom Field", {"dt": f["dt"], "fieldname": f["fieldname"]})
		if not name:
			continue
		changes = {
			p: f.get(p) for p in properties if p in f and frappe.db.get_value("Custom Field", name, p) != f[p]
		}
		if changes:
			cf = frappe.get_doc("Custom Field", name)
			cf.update(changes)
			cf.save(ignore_permissions=True)
			print(f"  Updated Custom Field: {f['dt']}.{f['fieldname']} {sorted(changes)}")


def create_item_specification_tab():
	fields = [
		{
			"dt": "Item",
			"fieldname": "specification_tab",
			"fieldtype": "Tab Break",
			"label": "Specification",
			"insert_after": "default_item_manufacturer",
		},
		{
			"dt": "Item",
			"fieldname": "item_spec_parameters",
			"fieldtype": "Table",
			"label": "Specification Parameters",
			"options": "Item Specification Parameter",
			"insert_after": "specification_tab",
		},
		{
			"dt": "Item",
			"fieldname": "label_templates",
			"fieldtype": "Table",
			"label": "Label Templates",
			"options": "Item Label Template",
			"insert_after": "item_spec_parameters",
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_pr_item():
	fields = [
		{
			"dt": "Purchase Receipt Item",
			"fieldname": "accounting_item_name",
			"fieldtype": "Data",
			"label": "Accounting Item Name",
			"insert_after": "item_name",
			"description": "Internal accounting nomenclature (filled by accounting)",
			"depends_on": "eval:cur_frm && ['На затвердженні','Проведено'].includes(cur_frm.doc.workflow_state)",
		},
		{
			"dt": "Purchase Receipt Item",
			"fieldname": "logistics_cost",
			"fieldtype": "Currency",
			"label": "Logistics Cost",
			"insert_after": "amount",
			"description": "Per-item logistics/shipping cost (filled by accounting)",
			"depends_on": "eval:cur_frm && ['На затвердженні','Проведено'].includes(cur_frm.doc.workflow_state)",
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_pr():
	fields = [
		{
			"dt": "Purchase Receipt",
			"fieldname": "packages_section",
			"fieldtype": "Section Break",
			"label": "Packages",
			"insert_after": "supplied_items",
			"collapsible": 1,
		},
		{
			"dt": "Purchase Receipt",
			"fieldname": "packages",
			"fieldtype": "Table",
			"label": "Packages",
			"options": "Purchase Receipt Package",
			"insert_after": "packages_section",
		},
	]
	_create_custom_fields(fields)


def create_custom_field_on_qi():
	fields = [
		{
			"dt": "Quality Inspection",
			"fieldname": "serial_inspections",
			"fieldtype": "Table",
			"label": "Serial Inspections",
			"options": "QI Serial Entry",
			"insert_after": "readings",
			"description": "Per-serial-number pass/fail inspection results",
		},
	]
	_create_custom_fields(fields)


def create_custom_field_on_qi_template():
	fields = [
		{
			"dt": "Quality Inspection Template",
			"fieldname": "variables",
			"fieldtype": "Table",
			"label": "Variables",
			"options": "QI Template Variable",
			"insert_after": "item_quality_inspection_parameter",
			"description": (
				"Named limits for the acceptance formulas (e.g. max_loss), optionally per item or "
				"attribute value, so they are edited here instead of inside a formula."
			),
		},
	]
	_create_custom_fields(fields)


def create_scan_field_on_serial_batch_bundle():
	fields = [
		{
			"dt": "Serial and Batch Bundle",
			"fieldname": "scan_serial_no",
			"fieldtype": "Data",
			"label": "Scan Serial / Batch No",
			"options": "Barcode",
			"insert_after": "serial_no_and_batch_no_tab",
			"depends_on": "eval:doc.docstatus === 0 && doc.item_code",
			"description": "Scanned value is appended to the entries table",
		},
	]
	_create_custom_fields(fields)


def create_custom_field_on_serial_no():
	fields = [
		{
			"dt": "Serial No",
			"fieldname": "inspection_status",
			"fieldtype": "Select",
			"label": "Стан перевірки",
			"options": "\nPass\nFail",
			"insert_after": "status",
			"read_only": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"description": "Auto-synced from submitted Quality Inspection",
		},
	]
	_create_custom_fields(fields)


def create_spool_lineage_fields():
	"""Reel a produced optical spool was wound from, denormalised onto the Serial No.

	Derivable from the Manufacture Stock Entry's consumed bundle, but only by walking
	several documents — and the question this answers ("a spool failed QC, whose fiber was
	it?") has to be one read. Written by `erpnext.devices.spool_lineage.stamp_source_batch`.
	"""
	fields = [
		{
			"dt": "Serial No",
			"fieldname": "source_batch_no",
			"fieldtype": "Link",
			"options": "Batch",
			"label": "Партія волокна",
			"insert_after": "inspection_status",
			"read_only": 1,
			"in_standard_filter": 1,
			"description": "Котушка волокна, з якої намотано цю котушку",
		},
		{
			"dt": "Serial No",
			"fieldname": "source_reel_supplier",
			"fieldtype": "Link",
			"options": "Supplier",
			"label": "Виробник волокна",
			"insert_after": "source_batch_no",
			"read_only": 1,
			"in_standard_filter": 1,
			"description": "Постачальник партії волокна",
		},
	]
	_create_custom_fields(fields)


def create_production_unit_fields():
	"""Fields the fiber optic spool line keeps on stock DocTypes.

	A material batch carries its incoming inspection verdict and its characteristics, so a
	route can refuse a batch nobody checked or one that does not fit the item. A machine is a Workstation scanned by its own barcode. The
	permanent serial points back at the Production Unit whose stage journal is its whole history.
	"""
	_create_custom_fields(
		fields := [
			{
				"dt": "Batch",
				"fieldname": "qc_status",
				"fieldtype": "Select",
				"options": "\nNeeds Inspection\nPassed\nFailed",
				"label": "Стан вхідного контролю",
				"insert_after": "supplier",
				"read_only": 1,
				"in_standard_filter": 1,
			},
			{
				"dt": "Batch",
				"fieldname": "reel_km",
				"fieldtype": "Float",
				"label": "Довжина від виробника, км",
				"insert_after": "qc_status",
				"precision": "3",
				"read_only": 1,
				"no_copy": 1,
				"in_list_view": 1,
				"description": "Як вказав виробник, не фактична довжина. За нею бобіна в прихідній накладній, замовленні й рахунку. Порожньо, якщо при прийманні її не вводили",
			},
			{
				"dt": "Batch",
				"fieldname": "measured_km",
				"fieldtype": "Float",
				"label": "Фактична довжина (замір), км",
				"insert_after": "reel_km",
				"precision": "3",
				"read_only": 1,
				"no_copy": 1,
				"in_list_view": 1,
				"description": "Виміряна рефлектометром або введена вручну на посту — скільки волокна на бобіні насправді",
			},
			{
				"dt": "Batch",
				"fieldname": "awaiting_posting",
				"fieldtype": "Check",
				"label": "Очікує проведення",
				"insert_after": "measured_km",
				"read_only": 1,
				"hidden": 1,
				"no_copy": 1,
				"description": "Документ, що створив партію (прихідна накладна, оприбуткування), ще не проведено",
			},
			{
				"dt": "Batch",
				"fieldname": "needs_measurement",
				"fieldtype": "Check",
				"label": "Потребує заміру",
				"insert_after": "awaiting_posting",
				"read_only": 1,
				"no_copy": 1,
				"in_standard_filter": 1,
				"description": "Прийнята без заміру, за довжиною від виробника: фактичну довжину ще не виміряли",
			},
			{
				"dt": "Batch",
				"fieldname": "returned_from_reject",
				"fieldtype": "Check",
				"label": "Повернута з браку",
				"insert_after": "measured_km",
				"read_only": 1,
			},
			{
				"dt": "Batch",
				"fieldname": "return_reason",
				"fieldtype": "Small Text",
				"label": "Причина повернення з браку",
				"insert_after": "returned_from_reject",
				"depends_on": "returned_from_reject",
				"read_only": 1,
			},
			{
				"dt": "Batch",
				"fieldname": "rejected_from",
				"fieldtype": "Link",
				"options": "Warehouse",
				"label": "Склад до браку",
				"insert_after": "return_reason",
				"depends_on": "rejected_from",
				"read_only": 1,
			},
			{
				"dt": "Batch",
				"fieldname": "batch_manufacturer",
				"fieldtype": "Link",
				"options": "Manufacturer",
				"label": "Виробник",
				"insert_after": "rejected_from",
				"in_standard_filter": 1,
			},
			{
				"dt": "Batch",
				"fieldname": "batch_attributes",
				"fieldtype": "Table",
				"options": "Batch Attribute",
				"label": "Характеристики",
				"insert_after": "batch_manufacturer",
			},
			{
				"dt": "Batch",
				"fieldname": "disposal_reason",
				"fieldtype": "Link",
				"options": "Disposal Reason",
				"label": "Причина утилізації",
				"insert_after": "batch_attributes",
				"in_standard_filter": 1,
			},
			{
				"dt": "Batch",
				"fieldname": "disposal_comment",
				"fieldtype": "Small Text",
				"label": "Коментар до утилізації",
				"insert_after": "disposal_reason",
				"depends_on": "disposal_reason",
			},
			{
				"dt": "Workstation",
				"fieldname": "barcode",
				"fieldtype": "Data",
				"label": "Штрихкод",
				"insert_after": "workstation_type",
				"unique": 1,
				"no_copy": 1,
			},
			{
				"dt": "Serial No",
				"fieldname": "production_unit",
				"fieldtype": "Link",
				"options": "Production Unit",
				"label": "Виріб у виробництві",
				"insert_after": "source_batch_no",
				"read_only": 1,
				"search_index": 1,
			},
			{
				"dt": "OTDR Measurement",
				"fieldname": "production_unit",
				"fieldtype": "Link",
				"options": "Production Unit",
				"label": "Виріб у виробництві",
				"insert_after": "serial_no",
				"read_only": 1,
				"search_index": 1,
			},
			{
				"dt": "Quality Inspection",
				"fieldname": "production_unit",
				"fieldtype": "Link",
				"options": "Production Unit",
				"label": "Виріб у виробництві",
				"insert_after": "item_serial_no",
				"read_only": 1,
				"search_index": 1,
			},
			{
				"dt": "Quality Inspection",
				"fieldname": "route_stage",
				"fieldtype": "Int",
				"label": "Етап маршруту",
				"insert_after": "production_unit",
				"read_only": 1,
				"depends_on": "production_unit",
			},
			{
				"dt": "Quality Inspection",
				"fieldname": "measurement_source",
				"fieldtype": "Select",
				"options": "\nManual\nScanner\nDevice\nApp",
				"label": "Джерело вимірювання",
				"insert_after": "route_stage",
				"read_only": 1,
				"depends_on": "production_unit",
			},
			{
				"dt": "Work Order",
				"fieldname": "sample_inspection_every",
				"fieldtype": "Int",
				"label": "Вибірковий контроль: кожен N-й",
				"description": "Порожньо — як у технологічному маршруті",
				"insert_after": "production_line",
				"allow_on_submit": 1,
				"no_copy": 1,
			},
		]
	)
	[
		_sync_field_properties("Batch", fieldname, ("label", "description"), fields)
		for fieldname in ("reel_km", "measured_km")
	]
	[
		frappe.make_property_setter(
			{
				"doctype": "Batch",
				"fieldname": "batch_qty",
				"property": prop,
				"value": value,
				"property_type": "Data" if prop == "label" else "Small Text",
			},
			validate_fields_for_doctype=False,
		)
		for prop, value in (
			("label", "Залишок за обліком"),
			("description", "За складськими рухами партії, не замір"),
		)
	]
	backfill_workstation_barcodes()


def setup_fo_stage_flow():
	from erpnext.manufacturing.flow.setup import setup as setup_flow
	from erpnext.manufacturing.fo.setup import setup

	setup_flow()
	setup()


def backfill_workstation_barcodes():
	from erpnext.manufacturing.fo.workstation import new_barcode

	for name in frappe.get_all("Workstation", filters={"barcode": ("is", "not set")}, pluck="name"):
		frappe.db.set_value("Workstation", name, "barcode", new_barcode(), update_modified=False)


def create_consumption_source_fields():
	"""What a consumption Stock Entry was posted for.

	`erpnext.manufacturing.consumption.consume` stamps the entry with the document it was
	posted for, so a second call for the same document finds the first entry instead of issuing
	the consumables twice, and cancelling the document can cancel the entry.
	"""
	fields = [
		{
			"dt": "Stock Entry",
			"fieldname": "consumption_recipe",
			"fieldtype": "Link",
			"options": "Consumption Recipe",
			"label": "Рецепт списання",
			"insert_after": "stock_entry_type",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"dt": "Stock Entry",
			"fieldname": "consumption_source_doctype",
			"fieldtype": "Link",
			"options": "DocType",
			"label": "Тип документа-джерела списання",
			"insert_after": "consumption_recipe",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "consumption_recipe",
		},
		{
			"dt": "Stock Entry",
			"fieldname": "consumption_source_name",
			"fieldtype": "Dynamic Link",
			"options": "consumption_source_doctype",
			"label": "Документ-джерело списання",
			"insert_after": "consumption_source_doctype",
			"read_only": 1,
			"no_copy": 1,
			"search_index": 1,
			"depends_on": "consumption_recipe",
		},
	]
	_create_custom_fields(fields)


def create_unit_route_fields():
	"""Which BOM operation puts the unit into stock, and where each step lands it.

	Read by `erpnext.manufacturing.unit_route`. The operations listed after the marked one are
	performed on a unit that is already in stock, so they are left out of the Work Order.
	"""
	fields = [
		{
			"dt": "BOM Operation",
			"fieldname": "enters_stock",
			"fieldtype": "Check",
			"label": "Одиниця на складі після цього кроку",
			"insert_after": "operation",
			"in_list_view": 1,
			"description": "Кроки нижче виконуються над одиницею, що вже на складі, і не входять до Work Order",
		},
		{
			"dt": "BOM Operation",
			"fieldname": "unit_target_warehouse",
			"fieldtype": "Link",
			"options": "Warehouse",
			"label": "Склад після кроку",
			"insert_after": "enters_stock",
			"description": "Порожньо — склад береться з робочого місця, а якщо й там порожньо, не змінюється",
		},
	]
	_create_custom_fields(fields)


def create_firmware_fields():
	"""Which firmware a BOM step flashes, and the version its Job Card froze.

	Read by `erpnext.manufacturing.flashing`. A BOM operation with a firmware is a flashing
	step; the card created from it carries the version that was current at that moment."""
	fields = [
		{
			"dt": "BOM Operation",
			"fieldname": "firmware",
			"fieldtype": "Link",
			"options": "Firmware",
			"label": "Прошивка",
			"insert_after": "operation",
			"in_list_view": 1,
			"description": "Заповнено — крок прошиває плату цією прошивкою; версія береться з останнього випуску",
		},
		{
			"dt": "BOM Operation",
			"fieldname": "firmware_version",
			"fieldtype": "Link",
			"options": "Firmware Version",
			"label": "Версія прошивки",
			"insert_after": "firmware",
			"depends_on": "firmware",
			"description": "Порожньо — береться остання випущена версія. Заповнено — саме цю версію буде прошито",
		},
		{
			"dt": "Serial Number Template",
			"fieldname": "board_serial_prefix",
			"fieldtype": "Data",
			"label": "Префікс серійного номера плати",
			"insert_after": "description",
			"length": 6,
			"description": "6 символів A-Z, 0-9. Плата отримує номер: префікс + 6 цифр (12 символів, ліміт прошивки)",
		},
		{
			"dt": "Serial No",
			"fieldname": "board_serial",
			"fieldtype": "Data",
			"label": "Серійний номер плати",
			"insert_after": "serial_no",
			"unique": 1,
			"read_only": 1,
			"search_index": 1,
			"in_standard_filter": 1,
			"no_copy": 1,
			"description": "Номер, записаний у плату хаба під час прошивки",
		},
		{
			"dt": "Job Card",
			"fieldname": "firmware",
			"fieldtype": "Link",
			"options": "Firmware",
			"label": "Прошивка",
			"insert_after": "operation",
			"read_only": 1,
		},
		{
			"dt": "Job Card",
			"fieldname": "firmware_version",
			"fieldtype": "Link",
			"options": "Firmware Version",
			"label": "Версія прошивки",
			"insert_after": "firmware",
			"read_only": 1,
		},
	]
	_create_custom_fields(fields)


def add_firmware_flashing_shortcut():
	"""Put the flashing page on the Manufacturing workspace (runtime, not the stock workspace JSON)."""
	if not frappe.db.exists("Workspace", "Manufacturing") or not frappe.db.exists(
		"Page", "firmware-flashing"
	):
		return

	label = "Прошивка плат"
	workspace = frappe.get_doc("Workspace", "Manufacturing")
	if any(s.link_to == "firmware-flashing" for s in workspace.shortcuts):
		return

	workspace.append(
		"shortcuts", {"label": label, "type": "Page", "link_to": "firmware-flashing", "color": "Blue"}
	)
	content = json.loads(workspace.content or "[]")
	content.append({"id": "firmwareFlashing", "type": "shortcut", "data": {"shortcut_name": label, "col": 3}})
	workspace.content = json.dumps(content)
	# Other shortcuts of this workspace point at documents that no longer exist; validating
	# them would fail the whole patch over rows that are not ours.
	workspace.flags.ignore_links = True
	workspace.save(ignore_permissions=True)
	print("  Added Manufacturing workspace shortcut: Firmware Flashing")


def remove_flight_test_status_from_serial_no():
	cf = frappe.db.exists("Custom Field", {"dt": "Serial No", "fieldname": "flight_test_status"})
	if cf:
		frappe.delete_doc("Custom Field", cf, force=True)
		print("  Removed Custom Field: Serial No.flight_test_status")


def create_custom_fields_on_work_order():
	fields = [
		{
			"dt": "Work Order",
			"fieldname": "serial_nos_html",
			"fieldtype": "HTML",
			"label": "Серійні номери",
			"insert_after": "has_serial_no",
			"depends_on": "has_serial_no",
		},
		{
			"dt": "Work Order",
			"fieldname": "production_line",
			"fieldtype": "Link",
			"options": "Production Line",
			"label": "Production Line",
			"insert_after": "serial_nos_html",
			"read_only": 1,
			"in_standard_filter": 1,
		},
		{
			"dt": "Work Order",
			"fieldname": "line_order_type",
			"fieldtype": "Select",
			"options": "\nDaily\nManual",
			"label": "Line Order Type",
			"insert_after": "production_line",
			"depends_on": "production_line",
			"read_only": 1,
			"description": "Daily: closing the line's day deletes the units nobody started and shrinks Qty to the started ones. Manual: released by the manager, never closed or topped up automatically.",
		},
		{
			"dt": "Work Order",
			"fieldname": "planned_qty",
			"fieldtype": "Int",
			"label": "Planned Qty",
			"insert_after": "line_order_type",
			"depends_on": "production_line",
			"read_only": 1,
			"no_copy": 1,
		},
	]
	_create_custom_fields(fields)
	_sync_field_properties("Work Order", "line_order_type", ("options", "description"), fields)
	backfill_production_line_work_orders()


def backfill_production_line_work_orders():
	"""Tag the Work Orders a line opened before they carried a link back to it.

	`_create_work_order` wrote only `"<line> (plan|overflow)"` into the description, so that is
	the one trace left of which line owns them.
	"""
	for line in frappe.get_all("Production Line", pluck="name"):
		for reason in ("plan", "overflow"):
			names = frappe.get_all(
				"Work Order",
				filters={"description": f"{line} ({reason})", "production_line": ["is", "not set"]},
				pluck="name",
			)
			for name in names:
				qty = frappe.db.get_value("Work Order", name, "qty")
				frappe.db.set_value(
					"Work Order",
					name,
					{"production_line": line, "line_order_type": "Daily", "planned_qty": qty},
					update_modified=False,
				)
			if names:
				print(f"  Tagged {len(names)} {reason} Work Orders with line {line}")


def create_custom_fields_on_employee():
	fields = [
		{
			"dt": "Employee",
			"fieldname": "shortname",
			"fieldtype": "Data",
			"label": "Shortname",
			"insert_after": "employee_name",
			"unique": 1,
		},
	]
	_create_custom_fields(fields)


def create_company_access_marker():
	fields = [
		{
			"dt": "User Permission",
			"fieldname": "company_access",
			"fieldtype": "Link",
			"label": "Company Access",
			"options": "User Company Access",
			"insert_after": "applicable_for",
			"read_only": 1,
			"in_list_view": 1,
			"description": "Created and removed by Company Access; manual changes are overwritten",
		},
	]
	_create_custom_fields(fields)


def create_ai_helper_user_fields():
	fields = [
		{
			"dt": "User",
			"fieldname": "ai_helper_section",
			"fieldtype": "Section Break",
			"label": "AI Helper",
			"insert_after": "api_secret",
			"collapsible": 1,
		},
		{
			"dt": "User",
			"fieldname": "ai_helper_token",
			"fieldtype": "Password",
			"label": "AI Helper Key",
			"insert_after": "ai_helper_section",
			"description": "Personal Anthropic API key or OAuth token. Overrides the company key.",
		},
	]
	_create_custom_fields(fields)


def create_salary_split_fields():
	fields = [
		{
			"dt": "Employee",
			"fieldname": "custom_total_salary",
			"fieldtype": "Currency",
			"label": "Total Salary",
			"options": "salary_currency",
			"precision": "2",
			"insert_after": "salary_information",
			"description": "What the employee gets in hand: the amount accrued to the card plus the cash part.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_official_salary",
			"fieldtype": "Currency",
			"label": "Official Salary",
			"options": "salary_currency",
			"precision": "2",
			"insert_after": "custom_total_salary",
			"description": "The amount accrued officially, before taxes.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_reservation_salary",
			"fieldtype": "Check",
			"label": "Salary Must Meet the Reservation Minimum",
			"insert_after": "custom_cash_salary",
			"description": "The official salary of this employee must not be below the minimum for military service reservation from the Payroll Tax Settings. The salary documents warn only about the employees marked here.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_official_only",
			"fieldtype": "Check",
			"label": "Official Salary Only (No Cash)",
			"insert_after": "custom_reservation_salary",
			"description": "The employee gets nothing in cash: Total Salary is what the official salary brings to the card, the Mgmt. Salary is zero. Salary documents keep their cash part at zero.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_cash_salary",
			"fieldtype": "Currency",
			"label": "Mgmt. Salary",
			"options": "salary_currency",
			"precision": "2",
			"insert_after": "custom_official_salary",
			"read_only": 1,
			"description": "Calculated: the total salary less the amount accrued to the card. Paid from the cash desk and not taxed.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_official_bonus",
			"fieldtype": "Currency",
			"label": "Official Bonus",
			"options": "salary_currency",
			"precision": "2",
			"insert_after": "custom_official_only",
			"description": "A one-month addition that counts as official salary without changing the Official Salary field. The amount in hand stays the same: what the bonus adds to the card is taken off the cash part of that month.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_official_bonus_month",
			"fieldtype": "Date",
			"label": "Official Bonus Month",
			"insert_after": "custom_official_bonus",
			"depends_on": "eval:doc.custom_official_bonus",
			"description": "The bonus applies to this month only; from the next month the salary is back to the Official Salary.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_official_salary_net",
			"fieldtype": "Currency",
			"label": "Accrued to the Card",
			"options": "salary_currency",
			"precision": "2",
			"insert_after": "custom_official_bonus_month",
			"read_only": 1,
			"description": "Calculated: the official salary less PIT 18% and military levy 5%, so 77% of it. The employer pays SSC 22% on top of the official salary — that is not withheld from the employee.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_salary_effective_from",
			"fieldtype": "Date",
			"label": "Salary Effective From",
			"insert_after": "custom_official_salary_net",
			"description": "The Salary Structure Assignment is created from this date. Defaults to the first day of the current month.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_employment_rate",
			"fieldtype": "Float",
			"precision": "2",
			"label": "Employment Rate",
			"insert_after": "employment_type",
			"depends_on": "eval:doc.employment_type == 'Part-time'",
			"description": "From 0 to 1: the share of a full working day and of the salary. 0.5 — half a day and half the salary; 0.2 — one fifth. The salary fields keep the full-time amounts. Empty means a full rate.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_job_type",
			"fieldtype": "Select",
			"label": "Place of Work",
			"options": "Main Job\nSecondary Job",
			"default": "Main Job",
			"insert_after": "custom_employment_rate",
			"description": "Main Job — the employee's main place of work, full or part time. Secondary Job — a second job held alongside a main one elsewhere or in another position.",
		},
		{
			"dt": "Salary Structure Assignment",
			"fieldname": "custom_employment_rate",
			"fieldtype": "Float",
			"precision": "2",
			"label": "Employment Rate",
			"insert_after": "variable",
			"read_only": 1,
		},
		{
			"dt": "Salary Structure Assignment",
			"fieldname": "custom_plain_official",
			"fieldtype": "Currency",
			"label": "Full-Time Official Salary",
			"insert_after": "custom_employment_rate",
			"read_only": 1,
		},
		{
			"dt": "Salary Structure Assignment",
			"fieldname": "custom_plain_cash",
			"fieldtype": "Currency",
			"label": "Full-Time Cash Salary",
			"insert_after": "custom_plain_official",
			"read_only": 1,
		},
		{
			"dt": "Salary Structure Assignment",
			"fieldname": "custom_official_bonus",
			"fieldtype": "Currency",
			"label": "Official Bonus",
			"insert_after": "custom_plain_cash",
			"read_only": 1,
		},
		{
			"dt": "Additional Salary",
			"fieldname": "custom_pay_in_cash",
			"fieldtype": "Check",
			"label": "Pay in Cash",
			"insert_after": "amount",
			"description": "The amount is moved into the cash payout instead of the official net pay.",
		},
	]
	_create_custom_fields(fields)
	_update_field_texts(fields)
	_update_field_layout(fields)
	_make_ctc_read_only()
	_backfill_total_salary()


def create_average_pay_fields():
	"""Страховий стаж і заробіток до ERP — з них рахуються лікарняні й відпускні за середньою."""
	fields = [
		{
			"dt": "Employee",
			"fieldname": "custom_salary_history_section",
			"fieldtype": "Section Break",
			"label": "Salary History",
			"insert_after": "custom_salary_effective_from",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_salary_history_html",
			"fieldtype": "HTML",
			"label": "Salary History",
			"insert_after": "custom_salary_history_section",
		},
		{
			"dt": "Attendance",
			"fieldname": "custom_official_absence",
			"fieldtype": "Check",
			"label": "Official Absence",
			"insert_after": "status",
			"default": "0",
			"depends_on": "eval:doc.status=='Absent'",
			"description": (
				"Unexcused absence recorded officially: reduces the official salary and the advance. "
				"Unchecked, the day is personal tracking and reduces only the cash salary."
			),
			"in_list_view": 0,
			"allow_on_submit": 0,
		},
		{
			"dt": "Employee",
			"fieldname": "custom_attendance_sheet_section",
			"fieldtype": "Section Break",
			"label": "Attendance Sheet",
			"insert_after": "holiday_list",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_attendance_sheet_html",
			"fieldtype": "HTML",
			"label": "Attendance Sheet",
			"insert_after": "custom_attendance_sheet_section",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_average_pay_section",
			"fieldtype": "Section Break",
			"label": "Vacation and Sick Pay",
			"insert_after": "custom_salary_history_html",
			"collapsible": 0,
		},
		{
			"dt": "Employee",
			"fieldname": "custom_insurance_html",
			"fieldtype": "HTML",
			"label": "Insurance Tenure Before Joining",
			"insert_after": "custom_average_pay_section",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_insurance_years",
			"fieldtype": "Int",
			"label": "Insurance Tenure Before Joining (Years)",
			"insert_after": "custom_insurance_html",
			"hidden": 1,
			"description": "The tenure earned before this company. The time worked here is added automatically; the total sets the sick pay percent: under 3 years — 50%, 3 to 5 — 60%, 5 to 8 — 70%, over 8 — 100%.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_insurance_months",
			"fieldtype": "Int",
			"label": "Insurance Tenure Before Joining (Months)",
			"insert_after": "custom_insurance_years",
			"hidden": 1,
		},
		{
			"dt": "Employee",
			"fieldname": "custom_insurance_months_table",
			"fieldtype": "Table",
			"label": "Insurance Tenure by Month",
			"options": "Employee Insurance Month",
			"insert_after": "custom_insurance_months",
			"description": "Insured days of every month (imported from the Pension Fund statement). The tenure on a date is the sum of the months before joining up to it plus the time worked here.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_sick_pay_in_full",
			"fieldtype": "Check",
			"label": "Sick Pay at 100%",
			"insert_after": "custom_disability_group",
			"description": "A privileged category (a war veteran and the like): sick pay is 100% whatever the tenure.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_opening_earnings",
			"fieldtype": "Table",
			"label": "Earnings Before ERP",
			"options": "Employee Opening Earning",
			"insert_after": "custom_insurance_months_table",
			"description": "Official earnings of the months that are not in ERP — the average wage for vacation and sick pay needs the last 12 months. A month paid through the Payroll Sheet replaces its row here.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_vacation_paid_opening",
			"fieldtype": "Float",
			"label": "Vacation Days Already Paid Officially",
			"insert_after": "custom_opening_earnings",
			"precision": "1",
			"description": "Calendar days of vacation already paid officially before the Vacation Pay Sheet. They cover the oldest requested days first.",
		},
	]
	_create_custom_fields(fields)
	_update_field_texts(fields)
	# Стаж до прийняття — один рядок «років / місяців» (public/js/custom/employee_insurance.js),
	# а самі поля сховані.
	_update_field_layout(fields)
	for fieldname in ("custom_insurance_years", "custom_insurance_months"):
		_sync_field_properties("Employee", fieldname, ["hidden"], fields)
	# Секції на своїх вкладках і без згортання: «Відпускні та лікарняні» й історія окладів —
	# у «Зарплаті», табель — в «Обліку робочого часу», «Лікарняні 100%» — в особистих даних.
	_sync_field_properties("Employee", "custom_average_pay_section", ["collapsible"], fields)


def create_identity_fields():
	"""РНОКПП (ІПН) — у паспортному блоці картки працівника, поряд із номером паспорта."""
	fields = [
		{
			"dt": "Employee",
			"fieldname": "custom_tax_id",
			"fieldtype": "Data",
			"label": "Tax Number (RNOKPP)",
			"insert_after": "passport_details_section",
			"description": "Ten digits of the taxpayer registration number. It must be unique across employees.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_id_document_type",
			"fieldtype": "Select",
			"label": "Identity Document",
			"options": "\nPassport of a Citizen of Ukraine\nForeign Passport\nResidence Permit\nOther",
			"insert_after": "custom_tax_id",
		},
	]
	_create_custom_fields(fields)
	_update_field_texts(fields)


def create_disability_fields():
	"""Група інвалідності в картці працівника — від неї залежить ставка ЄСВ (8,41% замість 22%)."""
	from erpnext.hr.payroll_tax import DISABILITY_GROUPS

	fields = [
		{
			"dt": "Employee",
			"fieldname": "custom_disability_group",
			"fieldtype": "Select",
			"label": "Disability Group",
			"options": "\n" + "\n".join(DISABILITY_GROUPS),
			"insert_after": "health_details",
			"description": "Any group gives the reduced SSC rate of 8.41% instead of 22%. Keep the MSEC certificate on file.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_disability_certificate",
			"fieldtype": "Data",
			"label": "MSEC Certificate",
			"insert_after": "custom_disability_group",
			"depends_on": "eval:doc.custom_disability_group",
			"description": "Number of the MSEC certificate or of the expert team decision — the ground for the reduced rate.",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_disability_issue_date",
			"fieldtype": "Date",
			"label": "Disability Established On",
			"insert_after": "custom_disability_certificate",
			"depends_on": "eval:doc.custom_disability_group",
		},
		{
			"dt": "Employee",
			"fieldname": "custom_disability_valid_till",
			"fieldtype": "Date",
			"label": "Disability Valid Till",
			"insert_after": "custom_disability_issue_date",
			"depends_on": "eval:doc.custom_disability_group",
			"description": "Leave it empty if the group is set for good.",
		},
	]
	_create_custom_fields(fields)
	_update_field_texts(fields)


def create_salary_tax_components():
	"""ПДФО / військовий збір / ЄСВ — без них листок не знає, що утримати з офіційної частини."""
	from erpnext.hr import payroll_tax

	payroll_tax.ensure_components()
	_default_minimum_wage()

	from erpnext.payroll_ua import enforcement

	enforcement.ensure_component()


def _default_minimum_wage():
	"""Порожня мінімальна зарплата в налаштуваннях показувалась нулем, хоч рахувалось від
	8 647: вписуємо законне число, щоб форма показувала те, з чого рахує."""
	from frappe.utils import flt

	from erpnext.hr.payroll_tax import MINIMUM_WAGE

	if flt(frappe.db.get_single_value("Payroll Tax Settings", "minimum_wage")):
		return

	frappe.db.set_single_value("Payroll Tax Settings", "minimum_wage", MINIMUM_WAGE)
	print(f"  Set Payroll Tax Settings.minimum_wage to {MINIMUM_WAGE}")


def _update_field_texts(fields):
	"""Підписи й підказки міняються частіше за самі поля, а `_create_custom_fields` наявне поле
	лише пропускає — тож текст оновлюємо окремо."""
	for f in fields:
		name = frappe.db.exists("Custom Field", {"dt": f["dt"], "fieldname": f["fieldname"]})

		if not name:
			continue

		values = {key: f[key] for key in ("label", "description", "options") if key in f}
		current = frappe.db.get_value("Custom Field", name, list(values), as_dict=True)

		if values and (not current or any(current.get(key) != value for key, value in values.items())):
			frappe.db.set_value("Custom Field", name, values)
			print(f"  Updated Custom Field text: {f['dt']}.{f['fieldname']}")


def _update_field_layout(fields):
	"""Порядок полів і «лише читання» теж міняються вже після створення поля — як і тексти,
	`_create_custom_fields` їх не чіпає."""
	changed = set()

	for f in fields:
		name = frappe.db.exists("Custom Field", {"dt": f["dt"], "fieldname": f["fieldname"]})

		if not name:
			continue

		values = {
			"insert_after": f.get("insert_after"),
			"read_only": f.get("read_only", 0),
			"precision": f.get("precision", ""),
		}
		current = frappe.db.get_value("Custom Field", name, list(values), as_dict=True)

		if any((current.get(key) or 0) != (value or 0) for key, value in values.items()):
			frappe.db.set_value("Custom Field", name, values)
			changed.add(f["dt"])
			print(f"  Updated Custom Field layout: {f['dt']}.{f['fieldname']}")

	for doctype in changed:
		frappe.clear_cache(doctype=doctype)


def _backfill_total_salary():
	"""Картки, заведені до появи «Разом ЗП»: сума на руки = на картку + готівка."""
	from frappe.utils import flt

	from erpnext.hr import payroll_tax

	if not frappe.db.has_column("Employee", "custom_total_salary"):
		return

	employees = frappe.get_all(
		"Employee",
		or_filters={"custom_official_salary": [">", 0], "custom_cash_salary": [">", 0]},
		fields=["name", "custom_total_salary", "custom_official_salary", "custom_cash_salary"],
	)
	employees = [employee for employee in employees if not flt(employee.custom_total_salary)]

	for employee in employees:
		total = flt(payroll_tax.net(employee.custom_official_salary) + flt(employee.custom_cash_salary), 2)
		frappe.db.set_value("Employee", employee.name, "custom_total_salary", total, update_modified=False)

	if employees:
		print(f"  Backfilled Employee.custom_total_salary: {len(employees)}")


def _make_ctc_read_only():
	"""CTC becomes the sum of the official and cash parts, so nobody may type it in by hand."""
	existing = frappe.db.exists(
		"Property Setter", {"doc_type": "Employee", "field_name": "ctc", "property": "read_only"}
	)
	if existing:
		print("  Property Setter exists: Employee.ctc.read_only")
		return

	frappe.get_doc(
		{
			"doctype": "Property Setter",
			"doctype_or_field": "DocField",
			"doc_type": "Employee",
			"field_name": "ctc",
			"property": "read_only",
			"property_type": "Check",
			"value": "1",
		}
	).insert(ignore_permissions=True)
	print("  Created Property Setter: Employee.ctc.read_only")


EMPLOYEE_OVERVIEW_HIDDEN_FIELDS = (
	"salutation",
	"employee_name",
	"shortname",
	"employee_number",
	"branch",
	"grade",
	"erpnext_user",
	"create_user_permission",
	"create_user_automatically",
	"does_not_fill_attendance_sheet",
)

EMPLOYEE_OVERVIEW_MOVES = (
	("overview_photo", "basic_information"),
	("column_break_9", "overview_photo"),
	("naming_series", "last_name"),
	("documents_section", "create_user_automatically"),
	("employee_documents", "documents_section"),
	("column_break1", "employee_name"),
	("reports_to", "employee_number"),
	("designation", "column_break_25"),
	("designation_name_en", "designation"),
	("kp_code", "designation_name_en"),
	("department_name_en", "department"),
	("kp_job_title", "kp_code"),
	("employment_type", "grade"),
	("user_id", "employment_type"),
	("custom_employment_rate", "employment_type"),
	("custom_job_type", "custom_employment_rate"),
	("does_not_fill_attendance_sheet", "user_id"),
	("subordinates_section", "does_not_fill_attendance_sheet"),
	("subordinates_html", "subordinates_section"),
	("cell_number", "last_name"),
	("passport_details_section", "does_not_fill_attendance_sheet"),
	("custom_tax_id", "passport_details_section"),
	("custom_id_document_type", "custom_tax_id"),
	("passport_number", "custom_id_document_type"),
	("valid_upto", "passport_number"),
	("column_break_73", "valid_upto"),
	("date_of_issue", "column_break_73"),
	("place_of_issue", "date_of_issue"),
)


def _move_field_after(order, move):
	fieldname, anchor = move
	if fieldname not in order or anchor not in order:
		return order
	rest = [name for name in order if name != fieldname]
	position = rest.index(anchor) + 1
	return [*rest[:position], fieldname, *rest[position:]]


def create_employee_overview_photo_field():
	_create_custom_fields(
		[
			{
				"dt": "Employee",
				"fieldname": "overview_photo",
				"fieldtype": "HTML",
				"insert_after": "basic_information",
			},
		]
	)


def create_employee_subordinates_fields():
	_create_custom_fields(
		[
			{
				"dt": "Employee",
				"fieldname": "does_not_fill_attendance_sheet",
				"fieldtype": "Check",
				"label": "Does Not Fill Attendance Sheet",
				"insert_after": "user_id",
				"hidden": 1,
				"description": (
					"Their direct reports show up in their manager's Attendance Sheet instead, "
					"or further up the chain if that manager is checked too."
				),
			},
			{
				"dt": "Employee",
				"fieldname": "subordinates_section",
				"fieldtype": "Section Break",
				"label": "Has Subordinates",
				"insert_after": "does_not_fill_attendance_sheet",
				"hidden": 1,
			},
			{
				"dt": "Employee",
				"fieldname": "subordinates_html",
				"fieldtype": "HTML",
				"insert_after": "subordinates_section",
			},
		]
	)


def create_employee_documents_fields():
	_create_custom_fields(
		[
			{
				"dt": "Employee",
				"fieldname": "documents_section",
				"fieldtype": "Section Break",
				"label": "Attached Documents",
				"insert_after": "create_user_automatically",
			},
			{
				"dt": "Employee",
				"fieldname": "employee_documents",
				"fieldtype": "Table",
				"options": "Employee Document",
				"insert_after": "documents_section",
			},
		]
	)


# Оклад: сума на руки, офіційна частина й готівка — поспіль, далі все, що їх уточнює. Порядок
# картки тримає Property Setter `field_order`, тож самого `insert_after` полю не досить.
EMPLOYEE_SALARY_MOVES = (
	("custom_total_salary", "salary_information"),
	("custom_official_salary", "custom_total_salary"),
	("custom_cash_salary", "custom_official_salary"),
	("custom_reservation_salary", "custom_cash_salary"),
	("custom_official_only", "custom_reservation_salary"),
	("custom_official_bonus", "custom_official_only"),
	("custom_official_bonus_month", "custom_official_bonus"),
	("custom_official_salary_net", "custom_official_bonus_month"),
	("custom_salary_effective_from", "custom_official_salary_net"),
	("ctc", "custom_salary_effective_from"),
)


def arrange_employee_overview_fields():
	_arrange_field_order("Employee", EMPLOYEE_OVERVIEW_MOVES + EMPLOYEE_SALARY_MOVES)


def _arrange_field_order(doctype, moves):
	current = [df.fieldname for df in frappe.get_meta(doctype, cached=False).fields]
	arranged = reduce(_move_field_after, moves, current)
	if arranged == current:
		return

	frappe.make_property_setter(
		{
			"doctype": doctype,
			"doctype_or_field": "DocType",
			"property": "field_order",
			"value": json.dumps(arranged),
			"property_type": "Data",
		},
		validate_fields_for_doctype=False,
	)
	frappe.clear_cache(doctype=doctype)
	print(f"  Arranged {doctype} field order")


EMPLOYEE_OVERVIEW_PROPERTIES = (
	("naming_series", "depends_on", "eval:doc.__islocal", "Code"),
	("designation", "label", "Designation (Ukrainian)", "Data"),
	("cell_number", "reqd", "1", "Check"),
)


def set_employee_overview_properties():
	for fieldname, prop, value, property_type in EMPLOYEE_OVERVIEW_PROPERTIES:
		existing = frappe.db.get_value(
			"Property Setter",
			{"doc_type": "Employee", "field_name": fieldname, "property": prop},
			"value",
		)
		if existing == value:
			continue
		frappe.make_property_setter(
			{
				"doctype": "Employee",
				"fieldname": fieldname,
				"property": prop,
				"value": value,
				"property_type": property_type,
			},
			validate_fields_for_doctype=False,
		)
		print(f"  Set {prop}: Employee.{fieldname}")

	frappe.clear_cache(doctype="Employee")


HR_MANAGER_ORG_RIGHTS = {
	"read": 1,
	"write": 1,
	"create": 1,
	"delete": 1,
	"report": 1,
	"export": 1,
	"print": 1,
	"email": 1,
	"share": 1,
}


def setup_hr_manager_org_permissions():
	for doctype in ("Department", "Designation"):
		if not frappe.db.exists("Custom DocPerm", {"parent": doctype}):
			continue

		existing = frappe.db.get_value(
			"Custom DocPerm",
			{"parent": doctype, "role": "HR Manager", "permlevel": 0},
			["name", *HR_MANAGER_ORG_RIGHTS],
			as_dict=True,
		)
		if not existing:
			_ensure_custom_docperm(doctype, "HR Manager", 0, HR_MANAGER_ORG_RIGHTS)
		elif any(existing.get(right) != value for right, value in HR_MANAGER_ORG_RIGHTS.items()):
			frappe.db.set_value("Custom DocPerm", existing.name, HR_MANAGER_ORG_RIGHTS)
			print(f"  Updated Custom DocPerm: {doctype} / HR Manager")
		else:
			continue

		frappe.clear_cache(doctype=doctype)


def create_designation_name_en_fields():
	_create_custom_fields(
		[
			{
				"dt": "Designation",
				"fieldname": "designation_name_en",
				"fieldtype": "Data",
				"label": "Designation (English)",
				"insert_after": "designation_name",
				"in_list_view": 1,
			},
			{
				"dt": "Employee",
				"fieldname": "designation_name_en",
				"fieldtype": "Data",
				"label": "Designation (English)",
				"insert_after": "designation",
				"fetch_from": "designation.designation_name_en",
				"read_only": 1,
			},
		]
	)


def create_department_name_en_fields():
	_create_custom_fields(
		[
			{
				"dt": "Department",
				"fieldname": "department_name_en",
				"fieldtype": "Data",
				"label": "Department (English)",
				"insert_after": "department_name",
				"in_list_view": 1,
			},
			{
				"dt": "Employee",
				"fieldname": "department_name_en",
				"fieldtype": "Data",
				"label": "Department (English)",
				"insert_after": "department",
				"fetch_from": "department.department_name_en",
				"read_only": 1,
			},
		]
	)


def backfill_employee_department_name_en():
	frappe.db.sql(
		"""
		update `tabEmployee` e
		join `tabDepartment` d on d.name = e.department
		set e.department_name_en = d.department_name_en
		where not (e.department_name_en <=> d.department_name_en)
		"""
	)


def create_employee_kp_fields():
	_create_custom_fields(
		[
			{
				"dt": "Employee",
				"fieldname": "kp_code",
				"fieldtype": "Autocomplete",
				"label": "KP Code",
				"insert_after": "designation_name_en",
			},
			{
				"dt": "Employee",
				"fieldname": "kp_job_title",
				"fieldtype": "Data",
				"label": "Professional Title",
				"length": 255,
				"insert_after": "kp_code",
				"read_only": 1,
				"hidden": 1,
			},
		]
	)


def backfill_employee_designation_name_en():
	frappe.db.sql(
		"""
		update `tabEmployee` e
		join `tabDesignation` d on d.name = e.designation
		set e.designation_name_en = d.designation_name_en
		where not (e.designation_name_en <=> d.designation_name_en)
		"""
	)


def hide_employee_overview_fields():
	meta = frappe.get_meta("Employee")
	present = [fieldname for fieldname in EMPLOYEE_OVERVIEW_HIDDEN_FIELDS if meta.has_field(fieldname)]
	custom = dict(
		frappe.get_all(
			"Custom Field",
			filters={"dt": "Employee", "fieldname": ["in", present]},
			fields=["fieldname", "name"],
			as_list=True,
		)
	)
	standard = [fieldname for fieldname in present if fieldname not in custom]

	for fieldname, name in custom.items():
		if frappe.db.get_value("Custom Field", name, "hidden"):
			continue
		frappe.db.set_value("Custom Field", name, "hidden", 1)
		print(f"  Hidden Custom Field: Employee.{fieldname}")

	for fieldname in standard:
		existing = frappe.db.get_value(
			"Property Setter",
			{"doc_type": "Employee", "field_name": fieldname, "property": "hidden"},
			"value",
		)
		if existing == "1":
			continue
		frappe.make_property_setter(
			{
				"doctype": "Employee",
				"fieldname": fieldname,
				"property": "hidden",
				"value": "1",
				"property_type": "Check",
			},
			validate_fields_for_doctype=False,
		)
		print(f"  Hidden field: Employee.{fieldname}")

	frappe.clear_cache(doctype="Employee")


def remove_label_templates_from_employee():
	cf = frappe.db.exists("Custom Field", {"dt": "Employee", "fieldname": "label_templates"})
	if cf:
		frappe.delete_doc("Custom Field", cf, force=True)
		print("  Removed Custom Field: Employee.label_templates")
	else:
		print("  Custom Field already removed: Employee.label_templates")


def remove_label_templates_from_workplace():
	cf = frappe.db.exists("Custom Field", {"dt": "Workplace", "fieldname": "label_templates"})
	if cf:
		frappe.delete_doc("Custom Field", cf, force=True)
		print("  Removed Custom Field: Workplace.label_templates")
	else:
		print("  Custom Field already removed: Workplace.label_templates")


def create_custom_fields_on_so():
	fields = [
		{
			"dt": "Sales Order",
			"fieldname": "dotchain_no",
			"fieldtype": "Data",
			"label": "Dotchain Number",
			"insert_after": "po_no",
			"description": "Optional. The order's number in Dotchain.",
		},
		{
			"dt": "Sales Order",
			"fieldname": "attachments_section",
			"fieldtype": "Section Break",
			"label": "Attachments",
			"insert_after": "items",
			"collapsible": 1,
		},
		{
			"dt": "Sales Order",
			"fieldname": "packages",
			"fieldtype": "Table",
			"label": "Packages",
			"options": "Sales Order Package",
			"insert_after": "attachments_section",
		},
		{
			"dt": "Sales Order",
			"fieldname": "pallets",
			"fieldtype": "Table",
			"label": "Pallets",
			"options": "Sales Order Pallet",
			"insert_after": "packages",
		},
		{
			"dt": "Sales Order",
			"fieldname": "attachment_tree_html",
			"fieldtype": "HTML",
			"label": "Attachment Tree",
			"insert_after": "pallets",
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_so_item():
	fields = [
		{
			"dt": "Sales Order Item",
			"fieldname": "source_type",
			"fieldtype": "Select",
			"label": "Source",
			"options": "Direct\nPackage\nBpAK\nPallet",
			"default": "Direct",
			"insert_after": "item_code",
			"read_only": 1,
			"in_list_view": 0,
		},
		{
			"dt": "Sales Order Item",
			"fieldname": "source_package",
			"fieldtype": "Link",
			"label": "Source Package",
			"options": "Package",
			"insert_after": "source_type",
			"read_only": 1,
		},
		{
			"dt": "Sales Order Item",
			"fieldname": "source_bpak",
			"fieldtype": "Link",
			"label": "Source BpAK",
			"options": "BpAK",
			"insert_after": "source_package",
			"read_only": 1,
		},
		{
			"dt": "Sales Order Item",
			"fieldname": "source_pallet",
			"fieldtype": "Link",
			"label": "Source Pallet",
			"options": "Pallet",
			"insert_after": "source_bpak",
			"read_only": 1,
		},
		{
			"dt": "Sales Order Item",
			"fieldname": "source_row_key",
			"fieldtype": "Data",
			"label": "Source Row Key",
			"insert_after": "source_pallet",
			"hidden": 1,
			"read_only": 1,
		},
	]
	_create_custom_fields(fields)


def create_custom_field_on_pallet():
	fields = [
		{
			"dt": "Pallet",
			"fieldname": "sales_order",
			"fieldtype": "Link",
			"label": "Sales Order",
			"options": "Sales Order",
			"insert_after": "status",
			"read_only": 1,
		},
	]
	_create_custom_fields(fields)


def create_custom_field_on_bpak_template():
	fields = [
		{
			"dt": "BpAK Template",
			"fieldname": "custom_шифр",
			"fieldtype": "Data",
			"label": "Шифр",
			"read_only": 1,
			"insert_after": "template_name",
		},
		{
			"dt": "BpAK Template",
			"fieldname": "specification_number_template",
			"fieldtype": "Link",
			"label": "Specification Number Template",
			"options": "Specification Number Template",
			"insert_after": "serial_no_series",
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_opportunity():
	fields = [
		{
			"dt": "Opportunity",
			"fieldname": "deal_tab",
			"fieldtype": "Tab Break",
			"label": "Deal",
			"insert_after": "total",
		},
		{
			"dt": "Opportunity",
			"fieldname": "participants_section",
			"fieldtype": "Section Break",
			"label": "Participants",
			"insert_after": "deal_tab",
		},
		{
			"dt": "Opportunity",
			"fieldname": "participants",
			"fieldtype": "Table",
			"label": "Participants",
			"options": "Opportunity Participant",
			"insert_after": "participants_section",
		},
		{
			"dt": "Opportunity",
			"fieldname": "deal_documents_section",
			"fieldtype": "Section Break",
			"label": "Deal Documents",
			"insert_after": "participants",
		},
		{
			"dt": "Opportunity",
			"fieldname": "deal_documents_html",
			"fieldtype": "HTML",
			"label": "Deal Documents",
			"insert_after": "deal_documents_section",
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_quotation():
	fields = [
		{
			"dt": "Quotation",
			"fieldname": "negotiation_status",
			"fieldtype": "Select",
			"label": "Negotiation Status",
			"options": "\nDraft\nInternal Approval\nSent to Client\nFeedback Received\nNeeds Editing\nResent\nApproved\nPartially Approved\nRejected\nConverted to Sales Order",
			"insert_after": "status",
			"in_standard_filter": 1,
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_quotation_item():
	fields = [
		{
			"dt": "Quotation Item",
			"fieldname": "supply_status",
			"fieldtype": "Select",
			"label": "Supply Status",
			"options": "\nFinished Goods\nNeeds Production\nNeeds R&D\nPartially In Stock\nAwaiting Purchase\nNeeds Technical Approval\nUnavailable",
			"insert_after": "stock_uom",
			"in_list_view": 0,
		},
	]
	_create_custom_fields(fields)


#: «Тип виконання» — picks the approval route of a Quotation.
QUOTATION_FULFILMENT_TYPES = ("Finished Goods Sale", "New Production", "Combined")

#: The only state in which a Quotation may be edited.
QUOTATION_DRAFT_STATE = "Опрацьовується"

QUOTATION_WORKFLOW_STATES = (
	(QUOTATION_DRAFT_STATE, "0", "Sales User", "Primary"),
	("Погодження складу", "0", "Stock Manager", "Warning"),
	("Погодження виробництва", "0", "Manufacturing User", "Warning"),
	("Погодження фінансів", "0", "Accounts Manager", "Warning"),
	("Погодження керівника виробництва", "0", "Manufacturing Manager", "Warning"),
	("Підтвердження клієнта", "0", "Sales User", "Info"),
	("Погоджено", "1", "Sales Manager", "Success"),
	("Відхилено", "0", "Sales Manager", "Danger"),
	("Скасовано", "2", "Sales Manager", "Danger"),
)

QUOTATION_WORKFLOW_ACTIONS = (
	"На погодження",
	"Погодити",
	"Повернути на доопрацювання",
	"Клієнт підтвердив",
	"Скасувати",
)

#: Roles that take part in the approval route but must not see money.
QUOTATION_APPROVER_ROLES = ("Stock Manager", "Manufacturing User")

#: Roles that take part in the approval route and do see money.
QUOTATION_FINANCIAL_ROLES = ("Accounts Manager", "Manufacturing Manager")

#: Quotation fields moved behind permlevel 1 — prices, discounts, totals, payment terms.
QUOTATION_RESTRICTED_FIELDS = (
	"currency_and_price_list",
	"selling_price_list",
	"price_list_currency",
	"plc_conversion_rate",
	"sec_break23",
	"base_total",
	"base_net_total",
	"total",
	"net_total",
	"taxes_section",
	"tax_category",
	"taxes_and_charges",
	"section_break_36",
	"taxes",
	"section_break_39",
	"base_total_taxes_and_charges",
	"total_taxes_and_charges",
	"totals",
	"base_grand_total",
	"base_rounding_adjustment",
	"base_rounded_total",
	"base_in_words",
	"grand_total",
	"rounding_adjustment",
	"rounded_total",
	"in_words",
	"section_break_44",
	"apply_discount_on",
	"base_discount_amount",
	"additional_discount_percentage",
	"discount_amount",
	"sec_tax_breakup",
	"other_charges_calculation",
	"item_wise_tax_details",
	"payment_schedule_section",
	"payment_terms_template",
	"payment_schedule",
)

#: The same, on the item rows.
QUOTATION_ITEM_RESTRICTED_FIELDS = (
	"section_break_16",
	"price_list_rate",
	"base_price_list_rate",
	"discount_and_margin",
	"margin_type",
	"margin_rate_or_amount",
	"rate_with_margin",
	"base_rate_with_margin",
	"discount_percentage",
	"discount_amount",
	"section_break1",
	"rate",
	"net_rate",
	"amount",
	"net_amount",
	"base_rate",
	"base_net_rate",
	"base_amount",
	"base_net_amount",
	"item_tax_rate",
	"item_tax_template",
	"valuation_rate",
	"gross_profit",
	"stock_uom_rate",
	"distributed_discount_amount",
)


def create_custom_fields_on_quotation_process():
	"""Fields the «Угода» spec adds on top of the stock Quotation."""
	fields = [
		{
			"dt": "Quotation",
			"description": "Picks the approval route. Can only be changed while the Quotation is being worked on.",
			"fieldname": "fulfilment_type",
			"fieldtype": "Select",
			"label": "Fulfilment Type",
			"options": "\n" + "\n".join(QUOTATION_FULFILMENT_TYPES),
			"in_standard_filter": 1,
			"insert_after": "order_type",
		},
		{
			"dt": "Quotation",
			"fieldname": "cancellation_section",
			"fieldtype": "Section Break",
			"label": "Cancellation",
			"depends_on": "eval:doc.cancellation_reason || doc.docstatus==2",
			"insert_after": "order_lost_reason",
		},
		{
			"dt": "Quotation",
			"fieldname": "cancellation_reason",
			"fieldtype": "Link",
			"label": "Cancellation Reason",
			"options": "Quotation Lost Reason",
			"insert_after": "cancellation_section",
		},
		{
			"dt": "Quotation",
			"fieldname": "cancellation_comment",
			"fieldtype": "Small Text",
			"label": "Cancellation Comment",
			"insert_after": "cancellation_reason",
		},
		{
			"dt": "Quotation",
			"fieldname": "fulfilment_section",
			"fieldtype": "Section Break",
			"label": "Sales Order Fulfilment",
			"insert_after": "opportunity",
		},
		{
			"dt": "Quotation",
			"fieldname": "fulfilment_html",
			"fieldtype": "HTML",
			"label": "Sales Order Fulfilment",
			"insert_after": "fulfilment_section",
		},
	]
	_create_custom_fields(fields)


def create_quotation_workflow_states():
	for state, _doc_status, _allow_edit, style in QUOTATION_WORKFLOW_STATES:
		if frappe.db.exists("Workflow State", state):
			continue
		frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
			ignore_permissions=True
		)
		print(f"  Created Workflow State: {state}")

	for action in QUOTATION_WORKFLOW_ACTIONS:
		if frappe.db.exists("Workflow Action Master", action):
			continue
		frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
			ignore_permissions=True
		)
		print(f"  Created Workflow Action: {action}")


def _quotation_route_transitions():
	"""One Workflow, three routes — the route is chosen by `fulfilment_type` conditions.

	Finished Goods Sale: Warehouse -> Finance -> Production Head -> Client
	New Production:      Production -> Finance -> Production Head -> Client
	Combined:            Warehouse -> Production -> Finance -> Production Head -> Client
	"""
	warehouse_first = "doc.fulfilment_type in ('Finished Goods Sale', 'Combined')"
	production_first = "doc.fulfilment_type == 'New Production'"

	transitions = [
		{
			"state": QUOTATION_DRAFT_STATE,
			"action": "На погодження",
			"next_state": "Погодження складу",
			"allowed": "Sales User",
			"condition": warehouse_first,
		},
		{
			"state": QUOTATION_DRAFT_STATE,
			"action": "На погодження",
			"next_state": "Погодження виробництва",
			"allowed": "Sales User",
			"condition": production_first,
		},
		{
			"state": "Погодження складу",
			"action": "Погодити",
			"next_state": "Погодження виробництва",
			"allowed": "Stock Manager",
			"condition": "doc.fulfilment_type == 'Combined'",
		},
		{
			"state": "Погодження складу",
			"action": "Погодити",
			"next_state": "Погодження фінансів",
			"allowed": "Stock Manager",
			"condition": "doc.fulfilment_type == 'Finished Goods Sale'",
		},
		{
			"state": "Погодження виробництва",
			"action": "Погодити",
			"next_state": "Погодження фінансів",
			"allowed": "Manufacturing User",
		},
		{
			"state": "Погодження фінансів",
			"action": "Погодити",
			"next_state": "Погодження керівника виробництва",
			"allowed": "Accounts Manager",
		},
		{
			"state": "Погодження керівника виробництва",
			"action": "Погодити",
			"next_state": "Підтвердження клієнта",
			"allowed": "Manufacturing Manager",
		},
		{
			"state": "Підтвердження клієнта",
			"action": "Клієнт підтвердив",
			"next_state": "Погоджено",
			"allowed": "Sales User",
		},
	]

	# Every approval step can send the document back, which voids the approvals collected
	# so far: the route restarts from its first stage.
	for state, role in (
		("Погодження складу", "Stock Manager"),
		("Погодження виробництва", "Manufacturing User"),
		("Погодження фінансів", "Accounts Manager"),
		("Погодження керівника виробництва", "Manufacturing Manager"),
		("Підтвердження клієнта", "Sales User"),
	):
		transitions.append(
			{
				"state": state,
				"action": "Повернути на доопрацювання",
				"next_state": QUOTATION_DRAFT_STATE,
				"allowed": role,
			}
		)

	# A Quotation can be dropped at any stage, but Frappe only allows a submitted document
	# to reach a cancelled state (doc_status 2): before approval the route ends in
	# «Відхилено», which is still a draft.
	for state, role in (
		(QUOTATION_DRAFT_STATE, "Sales User"),
		("Погодження складу", "Stock Manager"),
		("Погодження виробництва", "Manufacturing User"),
		("Погодження фінансів", "Accounts Manager"),
		("Погодження керівника виробництва", "Manufacturing Manager"),
		("Підтвердження клієнта", "Sales User"),
	):
		transitions.append(
			{
				"state": state,
				"action": "Скасувати",
				"next_state": "Відхилено",
				"allowed": role,
			}
		)

	transitions.append(
		{
			"state": "Погоджено",
			"action": "Скасувати",
			"next_state": "Скасовано",
			"allowed": "Sales Manager",
		}
	)

	for transition in transitions:
		transition["allow_self_approval"] = 1

	return transitions


def create_quotation_approval_workflow():
	workflow_name = "Quotation Approval Workflow"
	if frappe.db.exists("Workflow", workflow_name):
		print(f"  Workflow exists: {workflow_name}")
		return

	create_quotation_workflow_states()

	frappe.get_doc(
		{
			"doctype": "Workflow",
			"workflow_name": workflow_name,
			"document_type": "Quotation",
			"is_active": 1,
			"override_status": 0,
			"send_email_alert": 0,
			"workflow_state_field": "workflow_state",
			"states": [
				{
					"state": state,
					"doc_status": doc_status,
					"allow_edit": allow_edit,
					"is_optional_state": 0,
				}
				for state, doc_status, allow_edit, _style in QUOTATION_WORKFLOW_STATES
			],
			"transitions": _quotation_route_transitions(),
		}
	).insert(ignore_permissions=True)
	print(f"  Created Workflow: {workflow_name}")


def setup_quotation_approval_permissions():
	"""Approvers need write access to move the document; the state's `allow_edit` is what
	keeps them from changing its contents.

	Money lives at permlevel 1, so Warehouse and Production never see prices, discounts,
	totals or payment terms — an MVP requirement of the «Угода» spec."""
	props = []
	for fieldname in QUOTATION_RESTRICTED_FIELDS:
		props.append(("Quotation", fieldname, "permlevel", "1", "Int"))
	for fieldname in QUOTATION_ITEM_RESTRICTED_FIELDS:
		props.append(("Quotation Item", fieldname, "permlevel", "1", "Int"))
	_create_property_setters(props)

	for role in QUOTATION_APPROVER_ROLES + QUOTATION_FINANCIAL_ROLES:
		_ensure_custom_docperm("Quotation", role, 0, {"read": 1, "write": 1, "report": 1})

	# Only these two get to read what sits behind permlevel 1; Sales User and Sales Manager
	# already have it from the stock permissions.
	for role in QUOTATION_FINANCIAL_ROLES:
		_ensure_custom_docperm("Quotation", role, 1, {"read": 1, "report": 1})


def _ensure_custom_docperm(doctype, role, permlevel, rights):
	if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": permlevel}):
		print(f"  Custom DocPerm exists: {doctype} / {role} (permlevel {permlevel})")
		return

	frappe.get_doc(
		{
			"doctype": "Custom DocPerm",
			"parent": doctype,
			"parenttype": "DocType",
			"parentfield": "permissions",
			"role": role,
			"permlevel": permlevel,
			**rights,
		}
	).insert(ignore_permissions=True)
	print(f"  Created Custom DocPerm: {doctype} / {role} (permlevel {permlevel})")


def create_custom_fields_on_whatsapp_message():
	# The WhatsApp Message DocType ships with the frappe_whatsapp app, which is not
	# installed on every site (see apps.json). Without this guard the Custom Field
	# insert raises LinkValidationError and aborts the rest of execute().
	if not frappe.db.exists("DocType", "WhatsApp Message"):
		print("  Skipped WhatsApp Message fields: frappe_whatsapp not installed")
		return

	# Stores the failure reason from Meta's status webhook (e.g. error 131047
	# "Re-engagement message") so the Chat Center can show why a send failed.
	fields = [
		{
			"dt": "WhatsApp Message",
			"fieldname": "status_error",
			"label": "Status Error",
			"fieldtype": "Small Text",
			"insert_after": "status",
			"read_only": 1,
			"no_copy": 1,
		},
	]
	_create_custom_fields(fields)


def create_custom_fields_on_whatsapp_profiles():
	"""The customer behind a WhatsApp number (erpnext.crm.whatsapp_person): the name and
	photo we give them in ERP, over the name WhatsApp reports (`profile_name`)."""
	if not frappe.db.exists("DocType", "WhatsApp Profiles"):
		return
	_create_custom_fields(
		[
			{
				"dt": "WhatsApp Profiles",
				"fieldname": "custom_name",
				"label": "Name in ERP",
				"fieldtype": "Data",
				"insert_after": "profile_name",
			},
			{
				"dt": "WhatsApp Profiles",
				"fieldname": "image",
				"label": "Photo",
				"fieldtype": "Attach Image",
				"insert_after": "custom_name",
			},
		]
	)


def setup_whatsapp_user_role():
	"""Dedicated role that grants access to WhatsApp: the Chat Center page, the chat
	bubble, the phone-field icon and the form panel all key off read/create on
	WhatsApp Message (see whatsapp_chat._require_wa_access)."""
	from frappe.permissions import setup_custom_perms

	role = "WhatsApp User"
	for name in (role, "WhatsApp Manager"):
		if not frappe.db.exists("Role", name):
			frappe.get_doc(
				{
					"doctype": "Role",
					"role_name": name,
					"desk_access": 1,
				}
			).insert(ignore_permissions=True)
			print(f"  Created Role: {name}")

	perms = {
		"WhatsApp Message": {"read": 1, "create": 1, "write": 1},
		"WhatsApp Chat": {"read": 1, "create": 1, "write": 1},
	}
	# Managers follow every number read-only on the monitor page; writing still needs
	# Responsible on the number (erpnext.crm.whatsapp_access).
	grants = [
		(role, {**perms, "WhatsApp Profiles": {"read": 1}}),
		("WhatsApp Manager", {dt: {"read": 1} for dt in [*perms, "WhatsApp Profiles"]}),
	]
	for grant_role, grant in grants:
		for doctype, rights in grant.items():
			if not frappe.db.exists("DocType", doctype):
				print(f"  Skipped perms, DocType missing: {doctype}")
				continue
			# The first Custom DocPerm replaces the standard ones; copy those first so
			# System Manager keeps its rights.
			setup_custom_perms(doctype)
			existing = frappe.db.exists(
				"Custom DocPerm", {"parent": doctype, "role": grant_role, "permlevel": 0}
			)
			if existing:
				print(f"  Custom DocPerm exists: {doctype} / {grant_role}")
				continue
			frappe.get_doc(
				{
					"doctype": "Custom DocPerm",
					"parent": doctype,
					"parenttype": "DocType",
					"parentfield": "permissions",
					"role": grant_role,
					"permlevel": 0,
					**rights,
				}
			).insert(ignore_permissions=True)
			print(f"  Created Custom DocPerm: {doctype} / {grant_role}")

	# WhatsApp access is granted by the dedicated role only — drop the broad Sales
	# grants that predate it.
	for doctype in perms:
		if not frappe.db.exists("DocType", doctype):
			continue
		stale = frappe.get_all(
			"Custom DocPerm",
			filters={"parent": doctype, "role": ["in", ["Sales User", "Sales Manager"]]},
			pluck="name",
		)
		for name in stale:
			frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True, force=True)
			print(f"  Removed Custom DocPerm: {doctype} / {name}")

	frappe.clear_cache()


def create_military_unit_fields():
	"""«Військова частина» is maintained on the organization, never on the Lead.

	The Lead mirrors it read-only (see Lead.set_military_unit). Sales documents autofill
	it from their party (`erpnext.crm.utils.set_military_unit_from_party`) but stay
	editable, so a one-off deviation can be recorded on the document itself. The Prospect
	grids only display the value of the linked document."""
	fields = [
		{
			"dt": "Prospect",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "company_name",
		},
		{
			"dt": "Customer",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "customer_name",
		},
		{
			"dt": "Opportunity",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "customer_name",
			"in_standard_filter": 1,
		},
		{
			"dt": "Quotation",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "customer_name",
			"in_standard_filter": 1,
		},
		{
			"dt": "Sales Order",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "customer_name",
			"in_standard_filter": 1,
		},
		{
			"dt": "Issue",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "customer",
			"in_standard_filter": 1,
		},
		{
			"dt": "Prospect Lead",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "status",
			"fetch_from": "lead.military_unit",
			"read_only": 1,
			"in_list_view": 1,
		},
		{
			"dt": "Prospect Opportunity",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "contact_person",
			"fetch_from": "opportunity.military_unit",
			"read_only": 1,
			"in_list_view": 1,
		},
	]
	_create_custom_fields(fields)


def create_call_sign_fields():
	"""«Позивний» of the people sales deals with — most of them are known by it, not by a surname.

	It lives on the Contact, which is where a person is described, and on the Prospect, whose
	own contact person is often the only thing known about a unit that early on."""
	_create_custom_fields(
		[
			{
				"dt": "Contact",
				"fieldname": "call_sign",
				"fieldtype": "Data",
				"label": "Call Sign",
				"insert_after": "last_name",
				"in_list_view": 1,
				"in_standard_filter": 1,
			},
			{
				"dt": "Prospect",
				"fieldname": "call_sign",
				"fieldtype": "Data",
				"label": "Call Sign",
				"insert_after": "military_unit",
				"in_standard_filter": 1,
			},
		]
	)


def create_client_base_fields():
	"""State of the «Клієнтська база» page on the Contact: manager, favorite / hidden marks, comment.

	The work session lives on the Military Unit (its own DocType fields), not here.

	Also seeds the Call Result dictionary the page logs call outcomes against."""
	_create_custom_fields(
		[
			{
				"dt": "Contact",
				"fieldname": "client_base_section",
				"fieldtype": "Section Break",
				"label": "Client Base",
				"insert_after": "call_sign",
				"collapsible": 1,
			},
			{
				"dt": "Contact",
				"fieldname": "cb_manager",
				"fieldtype": "Link",
				"label": "Responsible Manager",
				"options": "User",
				"insert_after": "client_base_section",
				"in_standard_filter": 1,
			},
			{
				"dt": "Contact",
				"fieldname": "cb_favorite",
				"fieldtype": "Check",
				"label": "Favorite",
				"insert_after": "cb_manager",
				"no_copy": 1,
			},
			{
				"dt": "Contact",
				"fieldname": "cb_hidden",
				"fieldtype": "Check",
				"label": "Hidden",
				"insert_after": "cb_favorite",
				"no_copy": 1,
			},
			{
				"dt": "Contact",
				"fieldname": "cb_comment",
				"fieldtype": "Small Text",
				"label": "Client Base Comment",
				"insert_after": "cb_hidden",
				"no_copy": 1,
			},
		]
	)
	for name, color in (
		("No answer", "Gray"),
		("Call back later", "Orange"),
		("Interested", "Green"),
		("Proposal sent", "Blue"),
		("Refused", "Red"),
	):
		if not frappe.db.exists("Call Result", name):
			frappe.get_doc({"doctype": "Call Result", "result_name": name, "color": color}).insert(
				ignore_permissions=True
			)


def create_customer_prospect_link():
	"""Persisted trace of the Prospect a Customer was converted from.

	`Prospect.make_customer` returns an unsaved mapped doc, so flags set during mapping do
	not survive the client-side save. This field is what lets `Customer.after_insert`
	find the Leads that must be repointed (see prospect.propagate_customer_to_leads)."""
	fields = [
		{
			"dt": "Customer",
			"fieldname": "prospect",
			"fieldtype": "Link",
			"label": "Prospect",
			"options": "Prospect",
			"insert_after": "lead_name",
			"read_only": 1,
			"no_copy": 1,
		},
	]
	_create_custom_fields(fields)


def setup_lead_sources():
	"""«Канал залучення» values.

	Created with Ukrainian names on purpose: these are data records, not code, and their
	English forms ("Online", "Other", ...) are generic msgids whose translation would leak
	into unrelated parts of the UI. `Existing Customer` is stock and is left alone —
	Lead.before_insert still branches on it."""
	sources = [
		"Онлайн",
		"Офлайн",
		"Рекомендації",
		"Холодний контакт",
		"Державні закупівлі",
		"Партнерські організації",
		"Інше",
	]
	# version-16 dropped the Lead Source DocType in favour of frappe's UTM Source
	# (see erpnext/patches/v15_0/migrate_to_utm_analytics.py).
	doctype = "UTM Source" if frappe.db.exists("DocType", "UTM Source") else "Lead Source"
	for source in sources:
		if frappe.db.exists(doctype, source):
			continue
		field = "source_name" if doctype == "Lead Source" else "name"
		frappe.get_doc({"doctype": doctype, field: source}).insert(ignore_permissions=True)
		print(f"  Created {doctype}: {source}")


def setup_lead_permissions():
	"""Safety net for deployed sites that already have Custom DocPerm rows on Lead.

	Custom DocPerms shadow the DocType JSON permissions block entirely, so without this the
	`if_owner` restriction shipped in lead.json would silently do nothing."""
	if not frappe.db.exists("Custom DocPerm", {"parent": "Lead"}):
		return

	sales_user = frappe.db.exists("Custom DocPerm", {"parent": "Lead", "role": "Sales User", "permlevel": 0})
	if sales_user:
		frappe.db.set_value("Custom DocPerm", sales_user, {"if_owner": 1, "delete": 0})
		print("  Lead: Sales User restricted to own documents")

	sales_manager = frappe.db.exists(
		"Custom DocPerm", {"parent": "Lead", "role": "Sales Manager", "permlevel": 0}
	)
	if sales_manager:
		frappe.db.set_value("Custom DocPerm", sales_manager, "delete", 0)
		print("  Lead: Sales Manager delete revoked")

	frappe.clear_cache(doctype="Lead")


def setup_lead_next_action_notification():
	"""System reminder to the responsible manager on the day the next action is due."""
	name = "Lead Next Action Reminder"
	if frappe.db.exists("Notification", name):
		print(f"  Notification exists: {name}")
		return

	frappe.get_doc(
		{
			"doctype": "Notification",
			"name": name,
			"subject": "Next action due today: {{ doc.name }}",
			"document_type": "Lead",
			"is_standard": 0,
			"enabled": 1,
			"channel": "System Notification",
			"event": "Days After",
			"date_changed": "next_action_date",
			"days_in_advance": 0,
			"condition": "doc.status not in ('Converted to Opportunity', 'Not Relevant', 'Lost')",
			"message": (
				"Next action for Lead {{ doc.name }} ({{ doc.lead_name }}) is due today.\n\n"
				"{{ doc.next_action }}"
			),
			"recipients": [{"receiver_by_document_field": "lead_owner"}],
		}
	).insert(ignore_permissions=True)
	print(f"  Created Notification: {name}")


#: Stock Lead fields the sales process does not use. Hidden instead of removed so that
#: historical values stay readable through the API and the report builder.
LEAD_HIDDEN_FIELDS = (
	"salutation",
	"gender",
	"job_title",
	"annual_revenue",
	"no_of_employees",
	"industry",
	"fax",
	"market_segment",
	"qualification_tab",
	"qualification_status",
	"column_break_64",
	"qualified_by",
	"qualified_on",
)

#: «Мета звернення». Matches the Literal already declared on Lead.request_type.
LEAD_REQUEST_TYPES = (
	"Product Purchase",
	"Quotation Request",
	"Technical Information",
	"Demonstration",
	"Testing",
	"Consultation",
	"Partnership",
	"Training",
	"Other",
)

#: Stock option -> our option, for Leads created before the list was replaced.
LEAD_REQUEST_TYPE_MIGRATION = {
	"Product Enquiry": "Product Purchase",
	"Request for Information": "Technical Information",
	"Suggestions": "Other",
}

#: «Ймовірність переходу в Opportunity». The three original values keep their names.
LEAD_CONVERSION_PROBABILITIES = (
	"Very Low Probability",
	"Low Probability",
	"Medium Probability",
	"High Probability",
	"Very High Probability",
)


def allow_repeat_leads_from_one_contact():
	if frappe.db.get_single_value("CRM Settings", "allow_lead_duplication_based_on_emails"):
		return
	frappe.db.set_single_value("CRM Settings", "allow_lead_duplication_based_on_emails", 1)
	print("  CRM Settings: allowed several Leads per email")


def setup_lead_field_properties():
	"""Shape the stock Lead form around our sales process.

	Everything here is a Property Setter: lead.json stays as close to upstream as possible
	(see CLAUDE.md — deletions in stock files are what produces merge conflicts)."""
	props = []

	for fieldname in LEAD_HIDDEN_FIELDS:
		props.append(("Lead", fieldname, "hidden", "1", "Check"))

	# job_title also sits in the list view and the filter bar, which a hidden field has no
	# business doing.
	props.append(("Lead", "job_title", "in_list_view", "0", "Check"))
	props.append(("Lead", "job_title", "in_standard_filter", "0", "Check"))

	props.append(("Lead", "request_type", "label", "Purpose of Request", "Data"))
	props.append(("Lead", "request_type", "options", "\n" + "\n".join(LEAD_REQUEST_TYPES), "Text"))
	props.append(
		(
			"Lead",
			"conversion_probability",
			"options",
			"\n" + "\n".join(LEAD_CONVERSION_PROBABILITIES),
			"Text",
		)
	)
	props.append(("Lead", "utm_source", "label", "Engagement Channel", "Data"))

	# Business filters the sales team actually works by.
	for fieldname in ("status", "lead_owner", "request_type", "utm_source"):
		props.append(("Lead", fieldname, "in_standard_filter", "1", "Check"))

	_create_property_setters(props)
	_migrate_lead_request_types()


def _migrate_lead_request_types():
	"""Repoint values that are no longer in the option list, so the field stays editable."""
	for old, new in LEAD_REQUEST_TYPE_MIGRATION.items():
		names = frappe.get_all("Lead", filters={"request_type": old}, pluck="name")
		if not names:
			continue
		frappe.db.set_value("Lead", {"request_type": old}, "request_type", new, update_modified=False)
		print(f"  Lead.request_type: {old} -> {new} ({len(names)} rows)")


LEAD_FIRST_BLOCK_MOVES = (
	("customer", "last_name"),
	("prospect", "customer"),
	("type", "gender"),
	("request_type", "type"),
	("utm_source", "request_type"),
	("utm_medium", "utm_source"),
)


def create_engagement_channel_detail_field():
	_create_custom_fields(
		[
			{
				"dt": "UTM Medium",
				"fieldname": "engagement_channel",
				"fieldtype": "Link",
				"label": "Engagement Channel",
				"options": "UTM Source",
				"in_list_view": 1,
				"in_standard_filter": 1,
				"insert_after": "description",
			},
		]
	)


def setup_engagement_channel_details():
	details = [
		(detail, channel)
		for channel, channel_details in ENGAGEMENT_CHANNELS.items()
		for detail in channel_details
	]
	for detail, channel in details:
		if not frappe.db.exists("UTM Medium", detail):
			frappe.get_doc({"doctype": "UTM Medium", "name": detail, "engagement_channel": channel}).insert(
				ignore_permissions=True
			)
			print(f"  Created UTM Medium: {detail} ({channel})")
		elif frappe.db.get_value("UTM Medium", detail, "engagement_channel") != channel:
			frappe.db.set_value("UTM Medium", detail, "engagement_channel", channel)
			print(f"  UTM Medium {detail} -> {channel}")


def setup_lead_channel_properties():
	_create_property_setters(
		[
			("Lead", "utm_medium", "label", "Engagement Channel Detail", "Data"),
			("Lead", "utm_medium", "in_standard_filter", "1", "Check"),
			("Lead", "utm_source", "only_select", "1", "Check"),
			("Lead", "utm_medium", "only_select", "1", "Check"),
		]
	)


def create_lead_expense_fields():
	_create_custom_fields(
		[
			{
				"dt": "Lead",
				"fieldname": "expenses_tab",
				"fieldtype": "Tab Break",
				"label": "Expenses",
				"insert_after": "all_activities_html",
			},
			{
				"dt": "Lead",
				"fieldname": "expenses_html",
				"fieldtype": "HTML",
				"label": "Expenses",
				"insert_after": "expenses_tab",
			},
			{
				"dt": "Stock Entry",
				"fieldname": "lead_expense",
				"fieldtype": "Link",
				"label": "Lead Expense",
				"options": "Lead Expense",
				"read_only": 1,
				"insert_after": "stock_entry_type",
			},
		]
	)


def arrange_lead_fields():
	_arrange_field_order("Lead", LEAD_FIRST_BLOCK_MOVES)


#: «Статус» of an Opportunity. The three the sales process actually distinguishes.
OPPORTUNITY_STATUSES = ("New", "Converted to Quotation", "Lost")

#: Stock option -> our option.
OPPORTUNITY_STATUS_MIGRATION = {
	"Open": "New",
	"Replied": "New",
	"Closed": "Lost",
	"Quotation": "Converted to Quotation",
	"Converted": "Converted to Quotation",
}

#: Stock Opportunity fields the sales process does not use.
OPPORTUNITY_HIDDEN_FIELDS = (
	"utm_source",
	"organization_details_section",
	"no_of_employees",
	"annual_revenue",
	"industry",
	"market_segment",
	"column_break_23",
	# Replaced by customer_budget, which has to hold ranges and free text.
	"opportunity_amount",
	"base_opportunity_amount",
	# Replaced by probability_level — a manager's judgement, not a percentage.
	"probability",
)

#: «Етап переговорів» values.
OPPORTUNITY_SALES_STAGES = ("Requirement Clarification", "Solution Shaping")

#: «Причини втрати Пропозиції».
OPPORTUNITY_LOST_REASONS = (
	"Client cancelled the purchase",
	"Another supplier chosen",
	"Budget not agreed",
	"Deadlines not agreed",
	"Technical solution not agreed",
	"We declined",
	"No further contact established",
	"Purchase postponed indefinitely",
	"Need is no longer relevant",
	"Other",
)


def create_custom_fields_on_opportunity_process():
	"""Fields the «Пропозиція» spec adds on top of the stock Opportunity."""
	fields = [
		{
			"dt": "Opportunity",
			"description": "What the client named as their budget. May be an amount, a range or free text.",
			"fieldname": "customer_budget",
			"fieldtype": "Data",
			"label": "Client Budget (if known)",
			"insert_after": "opportunity_amount",
		},
		{
			"dt": "Opportunity",
			"fieldname": "probability_level",
			"fieldtype": "Select",
			"label": "Probability",
			"options": "\nLow\nMedium\nHigh",
			"in_standard_filter": 1,
			"insert_after": "probability",
		},
		{
			"dt": "Opportunity",
			"description": "One of the contacts of the linked Prospect or Customer.",
			"fieldname": "decision_maker",
			"fieldtype": "Link",
			"label": "Decision Maker",
			"options": "Contact",
			"insert_after": "opportunity_owner",
		},
		{
			"dt": "Opportunity",
			"fieldname": "next_action_section",
			"fieldtype": "Section Break",
			"label": "Next Action Control",
			"insert_after": "probability_level",
		},
		{
			"dt": "Opportunity",
			"fieldname": "next_action_type",
			"fieldtype": "Select",
			"label": "Next Action Type",
			"options": "\nCall\nLetter\nMeeting\nInternal Alignment\nAwaiting Client Response\nOther",
			"insert_after": "next_action_section",
		},
		{
			"dt": "Opportunity",
			"fieldname": "next_action_date",
			"fieldtype": "Date",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"label": "Next Action Date",
			"insert_after": "next_action_type",
		},
		{
			"dt": "Opportunity",
			"fieldname": "column_break_next_action",
			"fieldtype": "Column Break",
			"insert_after": "next_action_date",
		},
		{
			"dt": "Opportunity",
			"fieldname": "next_action_comment",
			"fieldtype": "Small Text",
			"label": "Next Action Comment",
			"insert_after": "column_break_next_action",
		},
		{
			"dt": "Opportunity",
			"default": "0",
			"fieldname": "next_action_overdue",
			"fieldtype": "Check",
			"hidden": 1,
			"label": "Next Action Overdue",
			"no_copy": 1,
			"read_only": 1,
			"insert_after": "next_action_comment",
		},
		{
			"dt": "Opportunity",
			"fieldname": "key_events_section",
			"fieldtype": "Section Break",
			"label": "Key Events",
			"insert_after": "next_action_overdue",
		},
		{
			"dt": "Opportunity",
			"default": "0",
			"fieldname": "demo_conducted",
			"fieldtype": "Check",
			"label": "Demonstration Conducted",
			"insert_after": "key_events_section",
		},
		{
			"dt": "Opportunity",
			"default": "0",
			"fieldname": "sample_sent",
			"fieldtype": "Check",
			"label": "Test Sample Sent",
			"insert_after": "demo_conducted",
		},
		{
			"dt": "Opportunity",
			"default": "0",
			"fieldname": "feedback_received",
			"fieldtype": "Check",
			"label": "Feedback Received",
			"insert_after": "sample_sent",
		},
		{
			"dt": "Opportunity",
			"fieldname": "customer_need_section",
			"fieldtype": "Section Break",
			"label": "Customer Need",
			"insert_after": "feedback_received",
		},
		{
			"dt": "Opportunity",
			"fieldname": "customer_need",
			"fieldtype": "Small Text",
			"label": "Customer Need",
			"insert_after": "customer_need_section",
		},
		{
			"dt": "Opportunity",
			"fieldname": "requirement_section",
			"fieldtype": "Section Break",
			"label": "Customer Requirement",
			"insert_after": "customer_need",
		},
		{
			"dt": "Opportunity",
			"fieldname": "requirement",
			"fieldtype": "Table",
			"label": "Customer Requirement",
			"options": "Lead Requirement",
			"insert_after": "requirement_section",
		},
	]
	_create_custom_fields(fields)


def setup_opportunity_field_properties():
	"""Shape the stock Opportunity form around the «Пропозиція» spec."""
	props = [
		("Opportunity", "status", "options", "\n".join(OPPORTUNITY_STATUSES), "Text"),
		("Opportunity", "status", "default", "New", "Data"),
		("Opportunity", "sales_stage", "label", "Negotiation Stage", "Data"),
		("Opportunity", "sales_stage", "in_standard_filter", "1", "Check"),
		("Opportunity", "opportunity_owner", "label", "Responsible Manager", "Data"),
		("Opportunity", "opportunity_owner", "in_standard_filter", "1", "Check"),
		("Opportunity", "order_lost_reason", "label", "Reason for Losing the Opportunity", "Data"),
		(
			"Opportunity",
			"order_lost_reason",
			"mandatory_depends_on",
			"eval:doc.status=='Lost'",
			"Data",
		),
	]

	for fieldname in OPPORTUNITY_HIDDEN_FIELDS:
		props.append(("Opportunity", fieldname, "hidden", "1", "Check"))

	_create_property_setters(props)
	_seed_opportunity_reference_data()


def _seed_opportunity_reference_data():
	for stage in OPPORTUNITY_SALES_STAGES:
		if frappe.db.exists("Sales Stage", stage):
			continue
		frappe.get_doc({"doctype": "Sales Stage", "stage_name": stage}).insert(ignore_permissions=True)
		print(f"  Created Sales Stage: {stage}")

	for reason in OPPORTUNITY_LOST_REASONS:
		if frappe.db.exists("Opportunity Lost Reason", reason):
			continue
		frappe.get_doc({"doctype": "Opportunity Lost Reason", "lost_reason": reason}).insert(
			ignore_permissions=True
		)
		print(f"  Created Opportunity Lost Reason: {reason}")


def create_v16_ported_fields():
	"""Fields that used to live in patched stock DocType JSONs on the v15 fork.

	On version-16 the stock JSONs are kept pristine (see CLAUDE.md: never edit a stock
	DocType JSON), so these ship as Custom Fields instead."""
	fields = [
		{
			"dt": "Supplier",
			"description": "Short code used in serial number generation (e.g., 'K' for a supplier)",
			"fieldname": "abbr",
			"fieldtype": "Data",
			"label": "Abbreviation",
			"length": 10,
			"insert_after": "supplier_name",
		},
		{
			"dt": "Lead",
			"description": "The unit this request belongs to. Drives the contact person search.",
			"fieldname": "military_unit",
			"fieldtype": "Link",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"label": "Military Unit",
			"options": "Military Unit",
			"insert_after": "status",
		},
		{
			"dt": "Lead",
			"fieldname": "contact_person",
			"fieldtype": "Link",
			"in_standard_filter": 1,
			"label": "Contact Person",
			"options": "Contact",
			"insert_after": "military_unit",
		},
		{
			"dt": "Lead",
			"description": "Full name of the contact person, or their call sign.",
			"fetch_from": "contact_person.full_name",
			"fieldname": "contact_display",
			"fieldtype": "Data",
			"in_list_view": 1,
			"label": "Contact",
			"read_only": 1,
			"insert_after": "contact_person",
		},
		{
			"dt": "Lead",
			"description": "Fill in when the organization is not a customer yet. A Lead may link either a Prospect or a Customer, not both.",
			"fieldname": "prospect",
			"fieldtype": "Link",
			"label": "Prospect",
			"options": "Prospect",
			"insert_after": "customer",
		},
		{
			"dt": "Lead",
			"fieldname": "customer_need_section",
			"fieldtype": "Section Break",
			"label": "Customer Need",
			"insert_after": "military_unit",
		},
		{
			"dt": "Lead",
			"fieldname": "customer_need",
			"fieldtype": "Small Text",
			"label": "Customer Need",
			"insert_after": "customer_need_section",
		},
		{
			"dt": "Lead",
			"fieldname": "requirement_section",
			"fieldtype": "Section Break",
			"label": "Customer Requirement",
			"insert_after": "customer_need",
		},
		{
			"dt": "Lead",
			"fieldname": "requirement",
			"fieldtype": "Table",
			"label": "Customer Requirement",
			"options": "Lead Requirement",
			"insert_after": "requirement_section",
		},
		{
			"dt": "Lead",
			"fieldname": "assessment_section",
			"fieldtype": "Section Break",
			"label": "Lead Assessment",
			"insert_after": "requirement",
		},
		{
			"dt": "Lead",
			"description": "The month for which the client has a purchase budget.",
			"fieldname": "required_month",
			"fieldtype": "Date",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"label": "Required Month",
			"insert_after": "assessment_section",
		},
		{
			"dt": "Lead",
			"fieldname": "column_break_assessment",
			"fieldtype": "Column Break",
			"insert_after": "required_month",
		},
		{
			"dt": "Lead",
			"fieldname": "conversion_probability",
			"fieldtype": "Select",
			"label": "Conversion Probability",
			"options": "\nLow Probability\nMedium Probability\nHigh Probability",
			"insert_after": "column_break_assessment",
		},
		{
			"dt": "Lead",
			"fieldname": "next_action_section",
			"fieldtype": "Section Break",
			"label": "Next Action Control",
			"insert_after": "conversion_probability",
		},
		{
			"dt": "Lead",
			"fieldname": "next_action",
			"fieldtype": "Small Text",
			"label": "Next Action",
			"insert_after": "next_action_section",
		},
		{
			"dt": "Lead",
			"fieldname": "next_action_date",
			"fieldtype": "Date",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"label": "Next Action Date",
			"insert_after": "next_action",
		},
		{
			"dt": "Lead",
			"fieldname": "column_break_next_action",
			"fieldtype": "Column Break",
			"insert_after": "next_action_date",
		},
		{
			"dt": "Lead",
			"default": "0",
			"fieldname": "next_action_overdue",
			"fieldtype": "Check",
			"hidden": 1,
			"label": "Next Action Overdue",
			"no_copy": 1,
			"read_only": 1,
			"insert_after": "column_break_next_action",
		},
		{
			"dt": "Lead",
			"depends_on": 'eval:doc.status=="Result of Processing"',
			"fieldname": "result_section",
			"fieldtype": "Section Break",
			"label": "Processing Result",
			"insert_after": "next_action_overdue",
		},
		{
			"dt": "Lead",
			"depends_on": 'eval:doc.status=="Result of Processing"',
			"fieldname": "processing_result",
			"fieldtype": "Small Text",
			"label": "Processing Result",
			"insert_after": "result_section",
		},
		{
			"dt": "Lead",
			"depends_on": "eval:doc.status == 'Postponed' || doc.return_date || doc.hold_reason",
			"fieldname": "hold_section",
			"fieldtype": "Section Break",
			"label": "On Hold Details",
			"insert_after": "processing_result",
		},
		{
			"dt": "Lead",
			"fieldname": "return_date",
			"fieldtype": "Date",
			"label": "Return Date",
			"insert_after": "hold_section",
		},
		{
			"dt": "Lead",
			"fieldname": "hold_reason",
			"fieldtype": "Small Text",
			"label": "Hold Reason",
			"insert_after": "return_date",
		},
		{
			"dt": "Lead",
			"depends_on": "eval:['Not Relevant', 'Lost'].includes(doc.status) || doc.close_reason",
			"fieldname": "close_section",
			"fieldtype": "Section Break",
			"label": "Closing Details",
			"insert_after": "hold_reason",
		},
		{
			"dt": "Lead",
			"fieldname": "close_reason",
			"fieldtype": "Small Text",
			"label": "Close Reason",
			"insert_after": "close_section",
		},
		{
			"dt": "Lead",
			"collapsible": 1,
			"depends_on": "eval:(doc.status_reversals || []).length",
			"fieldname": "reversal_section",
			"fieldtype": "Section Break",
			"label": "Status Reversal History",
			"insert_after": "close_reason",
		},
		{
			"dt": "Lead",
			"fieldname": "status_reversals",
			"fieldtype": "Table",
			"label": "Status Reversals",
			"no_copy": 1,
			"options": "Lead Status Reversal",
			"read_only": 1,
			"insert_after": "reversal_section",
		},
		{
			"dt": "Job Card",
			"fieldname": "auto_stock_entry",
			"fieldtype": "Link",
			"label": "Auto Stock Entry",
			"options": "Stock Entry",
			"read_only": 1,
			"hidden": 1,
			"no_copy": 1,
			"description": "Stock Entry auto-created on Job Card submit when Operation has Finishes to Stock enabled.",
			"insert_after": "serial_no",
		},
		{
			"dt": "Item",
			"depends_on": "has_serial_no",
			"fieldname": "serial_number_template",
			"fieldtype": "Link",
			"label": "Serial Number Template",
			"options": "Serial Number Template",
			"insert_after": "has_serial_no",
		},
		{
			"dt": "Item",
			"depends_on": "has_variants",
			"description": "Pattern for variant item code/name. Use {AttributeName} placeholders. Values are resolved from Short Name (falls back to Abbreviation). Example: БпЛА Укропчик {Розмір рами} {Номер ТУ} {Тип камери} {Призначення}",
			"fieldname": "variant_name_pattern",
			"fieldtype": "Data",
			"label": "Variant Name Pattern",
			"insert_after": "variant_based_on",
		},
		{
			"dt": "Item Attribute Value",
			"description": "Short display name used in technical code patterns (Specification Number Template). Falls back to abbreviation if empty.",
			"fieldname": "short_name",
			"fieldtype": "Data",
			"in_list_view": 1,
			"label": "Short Name",
			"insert_after": "abbr",
		},
		{
			"dt": "Item Attribute Value",
			"description": "Human-readable label used in variant name patterns (e.g. 'прот', 'терм'). Falls back to short_name, then abbreviation.",
			"fieldname": "display_name",
			"fieldtype": "Data",
			"in_list_view": 1,
			"label": "Display Name",
			"insert_after": "short_name",
		},
		{
			"dt": "Item Attribute Value",
			"description": "Optional. When this attribute value is used in a variant, the linked item will replace the template item in the BOM.",
			"fieldname": "linked_item",
			"fieldtype": "Link",
			"in_list_view": 1,
			"label": "Linked Item",
			"options": "Item",
			"insert_after": "display_name",
		},
	]
	_create_custom_fields(fields)
	_sync_custom_field_properties(fields, ("label", "description"))


def set_v16_ported_properties():
	"""Property Setters replacing stock-JSON property tweaks carried on the v15 fork."""
	props = [
		("Item", "serial_no_series", "read_only_depends_on", "serial_number_template", "Data"),
		("Job Card", "serial_no", "hidden", "0", "Check"),
		("Employee", "attendance_device_id", "label", "Barcode", "Data"),
		("Employee", "attendance_device_id", "options", "Barcode", "Text"),
	]
	for doctype, fieldname, prop, value, property_type in props:
		if not frappe.db.exists("DocType", doctype):
			continue
		name = f"{doctype}-{fieldname}-{prop}"
		if frappe.db.exists("Property Setter", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Property Setter",
				"doctype_or_field": "DocField",
				"doc_type": doctype,
				"field_name": fieldname,
				"property": prop,
				"value": value,
				"property_type": property_type,
			}
		).insert(ignore_permissions=True)
		print(f"  Created Property Setter: {name}")

	# Quotation keeps a change log on the v15 fork.
	if not frappe.db.exists("Property Setter", "Quotation-main-track_changes"):
		frappe.get_doc(
			{
				"doctype": "Property Setter",
				"doctype_or_field": "DocType",
				"doc_type": "Quotation",
				"property": "track_changes",
				"value": "1",
				"property_type": "Check",
			}
		).insert(ignore_permissions=True)
		print("  Created Property Setter: Quotation.track_changes")


def _restore_standard_perms(doctype):
	"""Make sure every standard DocPerm row of `doctype` also exists as a Custom DocPerm.

	Custom DocPerm is all-or-nothing: one row shadows the whole standard permission set. The
	standard rows themselves survive in `tabDocPerm` (migrate re-syncs them from the DocType
	JSON), so they can be copied back verbatim.
	"""
	standard = frappe.get_all("DocPerm", fields="*", filters={"parent": doctype})
	if not standard:
		return

	existing = {
		(p.role, p.permlevel, p.if_owner)
		for p in frappe.get_all(
			"Custom DocPerm",
			fields=["role", "permlevel", "if_owner"],
			filters={"parent": doctype},
		)
	}
	for row in standard:
		if (row.role, row.permlevel, row.if_owner) in existing:
			continue
		custom = frappe.new_doc("Custom DocPerm")
		custom.update(row)
		custom.insert(ignore_permissions=True)
		print(f"  Restored Custom DocPerm: {doctype} / {row.role} (permlevel {row.permlevel})")


def setup_chat_manager_role():
	"""Role that may permanently remove an archived chat with all its messages and files
	(see employee_chat.purge_thread — the check is a plain role-level delete permission on
	Chat Thread, so it can be re-assigned in the Role Permission Manager)."""
	role = "Chat Manager"
	if not frappe.db.exists("Role", role):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": role,
				"desk_access": 1,
			}
		).insert(ignore_permissions=True)
		print(f"  Created Role: {role}")

	doctype = "Chat Thread"
	if not frappe.db.exists("DocType", doctype):
		print(f"  Skipped perms, DocType missing: {doctype}")
		return

	# The moment one Custom DocPerm row exists for a DocType, frappe's meta REPLACES the
	# standard permissions with the custom ones (Meta.set_custom_permissions). Inserting the
	# Chat Manager row on its own therefore deleted read for System Manager and Employee, and
	# the chat launcher disappeared for everyone (it gates on `can_read` for Chat Thread).
	# Copy the standard rows into Custom DocPerm first, and repair installs that lost them.
	_restore_standard_perms(doctype)

	if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
		print(f"  Custom DocPerm exists: {doctype} / {role}")
		return
	frappe.get_doc(
		{
			"doctype": "Custom DocPerm",
			"parent": doctype,
			"parenttype": "DocType",
			"parentfield": "permissions",
			"role": role,
			"permlevel": 0,
			"read": 1,
			"delete": 1,
		}
	).insert(ignore_permissions=True)
	print(f"  Created Custom DocPerm: {doctype} / {role}")


def restore_standard_navbar_items():
	"""Put back the standard entries of the navbar dropdowns.

	On 2026-08-07 a migrate emptied `Navbar Settings.settings_dropdown` down to a single stale
	"Delete Demo Data" row (its action calls `erpnext.demo`, a module that no longer exists), so
	the avatar menu rendered as an empty white box — no My Settings, no Log out. The items are
	seeded only by `frappe.utils.install.add_standard_navbar_items`, which returns early once both
	dropdowns are non-empty, so nothing ever repaired it.

	Matching is by `item_label`, the key frappe itself uses in its navbar patches. Rows that exist
	are left alone (a hidden standard item stays hidden), so this is safe on every deploy.
	"""
	settings = frappe.get_single("Navbar Settings")
	changed = False

	dead = [row for row in settings.settings_dropdown if row.action and "erpnext.demo" in row.action]
	for row in dead:
		settings.settings_dropdown.remove(row)
		changed = True
		print(f"  Removed dead navbar item: {row.item_label}")

	for fieldname, hook in (
		("settings_dropdown", "standard_navbar_items"),
		("help_dropdown", "standard_help_items"),
	):
		have = {(row.item_label or "").strip() for row in settings.get(fieldname)}
		for item in frappe.get_hooks(hook):
			label = (item.get("item_label") or "").strip()
			# The separator has no label and no identity — only add one if the list is empty.
			if not label and have:
				continue
			if label in have:
				continue
			settings.append(fieldname, item)
			have.add(label)
			changed = True
			print(f"  Restored navbar item: {fieldname} / {label or 'Separator'}")

	if not changed:
		print("  Navbar items OK")
		return

	# Deleting a standard item is refused by NavbarSettings.validate outside of a patch run.
	frappe.flags.in_patch = True
	try:
		settings.save(ignore_permissions=True)
	finally:
		frappe.flags.in_patch = False
	frappe.clear_cache()


def create_responsible_employee_dimension():
	"""Track the person a stock item belongs to as an Inventory Dimension.

	Replaces the per-person warehouses under "МО": one R&D warehouse plus a
	Responsible Employee dimension that keeps a per-person balance inside it.
	The doctype creates the Link fields on every stock document and the
	`responsible_employee` column on Stock Ledger Entry by itself.
	"""
	existing = frappe.db.exists("Inventory Dimension", {"dimension_name": RESPONSIBLE_EMPLOYEE_DIMENSION})
	if existing:
		print(f"  Inventory Dimension exists: {RESPONSIBLE_EMPLOYEE_DIMENSION}")
		enforce_responsible_employee_stock(existing)
	else:
		frappe.get_doc(
			{
				"doctype": "Inventory Dimension",
				"dimension_name": RESPONSIBLE_EMPLOYEE_DIMENSION,
				"reference_document": "Employee",
				"apply_to_all_doctypes": 1,
				"reqd": 0,
				"validate_negative_stock": 1,
			}
		).insert(ignore_permissions=True)
		print(f"  Created Inventory Dimension: {RESPONSIBLE_EMPLOYEE_DIMENSION}")

	relax_rejected_responsible_employee()
	ignore_user_permissions_on_responsible_employee()
	create_serial_no_responsible_field()
	create_serial_no_manufacturer_field()


def create_serial_no_manufacturer_field():
	"""Brand («Торгова марка») the serial was made under, shown next to the holder company."""
	from erpnext.stock.serial_manufacturer import backfill_serial_manufacturer

	_create_custom_fields(
		[
			{
				"dt": "Serial No",
				"fieldname": "manufacturer_brand",
				"fieldtype": "Data",
				"label": "Manufacturer",
				"insert_after": "company",
				"read_only": 1,
				"in_standard_filter": 1,
				"search_index": 1,
			}
		]
	)
	backfill_serial_manufacturer()
	frappe.db.commit()


def ignore_user_permissions_on_responsible_employee():
	"""Stop Frappe from prefilling the dimension with the user's own Employee.

	An Employee linked to a User gets an Employee User Permission, and Frappe uses a single
	permitted value as the default of every Link to Employee, on every new row in every
	warehouse. Custody is only meant for R&D, and outside it that stray value made issues fail
	the per-person negative stock check. The R&D default is set on purpose by
	`erpnext.stock.responsible_employee`, not by user permissions.
	"""
	fields = frappe.get_all(
		"Custom Field",
		filters={
			"fieldname": (
				"in",
				[
					RESPONSIBLE_EMPLOYEE_FIELD,
					f"to_{RESPONSIBLE_EMPLOYEE_FIELD}",
					f"from_{RESPONSIBLE_EMPLOYEE_FIELD}",
					f"rejected_{RESPONSIBLE_EMPLOYEE_FIELD}",
				],
			),
			"options": "Employee",
			"ignore_user_permissions": 0,
		},
		pluck="name",
	)

	for name in fields:
		frappe.db.set_value("Custom Field", name, "ignore_user_permissions", 1, update_modified=False)
		print(f"  Ignored user permissions: {name}")

	if fields:
		frappe.clear_cache()


def enforce_responsible_employee_stock(name):
	"""Turn on the per-person negative stock check on an already created dimension.

	Without it the dimension is only a label: a person could hand over more than they
	hold as long as the warehouse as a whole covered it, and their balance silently went
	negative. `StockLedgerEntry.validate_inventory_dimension_negative_stock` does the
	check, but only for dimensions that ask for it.

	`validate_negative_stock` is one of the few fields `InventoryDimension.do_not_update_document`
	still allows to change once stock transactions exist, so this is safe to flip late.
	"""
	if frappe.db.get_value("Inventory Dimension", name, "validate_negative_stock"):
		print("  Responsible Employee already validates negative stock")
		return

	frappe.db.set_value("Inventory Dimension", name, "validate_negative_stock", 1)
	frappe.clear_cache()
	print("  Responsible Employee now validates negative stock")


def create_serial_no_responsible_field():
	"""Store the responsible employee on the Serial No itself.

	The dimension lives on Stock Ledger Entry, and `get_inventory_documents()` excludes
	Serial No from the doctypes it generates fields on, so custody of a single serial was
	only reachable through a three table join. A serial is one unit, so the holder is a
	property of the serial — kept in step with `warehouse` by
	`erpnext.stock.responsible_employee.set_serial_no_responsible`.
	"""
	_create_custom_fields(
		[
			{
				"dt": "Serial No",
				"fieldname": RESPONSIBLE_EMPLOYEE_FIELD,
				"fieldtype": "Link",
				"options": "Employee",
				"label": "Responsible Employee",
				"insert_after": "warehouse",
				"read_only": 1,
				"search_index": 1,
				"in_standard_filter": 1,
			}
		]
	)


def relax_rejected_responsible_employee():
	"""Drop the stock "mandatory when something was rejected" rule from the dimension.

	`InventoryDimension.get_dimension_fields()` hardcodes
	`mandatory_depends_on = "eval:doc.rejected_qty > 0"` on the `rejected_<dimension>` field of
	Purchase Receipt / Purchase Invoice Item, no matter whether the dimension itself is `reqd`.
	Ours is not: custody only has to be recorded inside the R&D warehouse, and that is enforced
	server-side by `erpnext.stock.responsible_employee.validate_responsible_employee`, which also
	fills the field with the Employee of the current user. The client-side rule fired on every
	rejected row of every warehouse and blocked the save before the server ever ran.
	"""
	fields = frappe.get_all(
		"Custom Field",
		filters={
			"fieldname": f"rejected_{RESPONSIBLE_EMPLOYEE_FIELD}",
			"mandatory_depends_on": ("!=", ""),
		},
		pluck="name",
	)

	for name in fields:
		frappe.db.set_value(
			"Custom Field", name, {"mandatory_depends_on": "", "reqd": 0}, update_modified=False
		)
		print(f"  Cleared mandatory_depends_on: {name}")

	if fields:
		frappe.clear_cache()


def _create_property_setters(props):
	"""props: (doctype, fieldname, property, value, property_type) tuples."""
	for doctype, fieldname, prop, value, property_type in props:
		if not frappe.db.exists("DocType", doctype):
			continue

		name = f"{doctype}-{fieldname}-{prop}"
		if frappe.db.exists("Property Setter", name):
			print(f"  Property Setter exists: {name}")
			continue

		frappe.get_doc(
			{
				"doctype": "Property Setter",
				"doctype_or_field": "DocField",
				"doc_type": doctype,
				"field_name": fieldname,
				"property": prop,
				"value": value,
				"property_type": property_type,
			}
		).insert(ignore_permissions=True)
		print(f"  Created Property Setter: {name}")


def _create_custom_fields(fields):
	for f in fields:
		existing = frappe.db.exists("Custom Field", {"dt": f["dt"], "fieldname": f["fieldname"]})
		if existing:
			print(f"  Custom Field exists: {f['dt']}.{f['fieldname']}")
			continue

		doc = frappe.get_doc(
			{
				"doctype": "Custom Field",
				**f,
			}
		)
		doc.insert(ignore_permissions=True)
		print(f"  Created Custom Field: {f['dt']}.{f['fieldname']}")


def _sync_field_properties(dt, fieldname, properties, fields):
	"""Bring an existing Custom Field's `properties` in line with its definition in `fields`.

	`_create_custom_fields` skips a field that exists, so a value added to a Select later never
	reached sites that already had it.
	"""
	definition = next((f for f in fields if f["dt"] == dt and f["fieldname"] == fieldname), None)
	name = frappe.db.exists("Custom Field", {"dt": dt, "fieldname": fieldname})
	if not definition or not name:
		return
	for prop in properties:
		if prop in definition and frappe.db.get_value("Custom Field", name, prop) != definition[prop]:
			frappe.db.set_value("Custom Field", name, prop, definition[prop])
			print(f"  Updated Custom Field {dt}.{fieldname}: {prop}")
			frappe.clear_cache(doctype=dt)


def setup_group_access_fields():
	"""Auto-sharing settings on Employee Group.

	A DocShare row can name an Employee Group instead of a user, so one row grants the whole
	group access. These fields let a group lead decide that whatever the group creates is
	shared with the group automatically."""
	_create_custom_fields(
		[
			{
				"dt": "Employee Group",
				"fieldname": "group_access_section",
				"fieldtype": "Section Break",
				"label": "Group Access",
				"insert_after": "employee_list",
			},
			{
				"dt": "Employee Group",
				"fieldname": "auto_share_enabled",
				"fieldtype": "Check",
				"label": "Share Created Documents With Group",
				"description": (
					"Documents created by a member are shared with the whole group automatically."
				),
				"insert_after": "group_access_section",
			},
			{
				"dt": "Employee Group",
				"fieldname": "auto_share_write",
				"fieldtype": "Check",
				"label": "Group Can Edit",
				"description": "Without this the group only gets read access.",
				"depends_on": "auto_share_enabled",
				"insert_after": "auto_share_enabled",
			},
			{
				"dt": "Employee Group",
				"fieldname": "auto_share_doctypes",
				"fieldtype": "Table",
				"label": "Auto-Shared Document Types",
				"options": "Access Group Doctype",
				"depends_on": "auto_share_enabled",
				"insert_after": "auto_share_write",
			},
		]
	)


def setup_group_access_role():
	"""Let a department lead run their own group instead of filing a ticket with the ERP team.

	Employee Group ships with a System Manager-only permission block, which is exactly the
	bottleneck this feature exists to remove."""
	role = "Group Access Manager"
	if not frappe.db.exists("Role", role):
		frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
			ignore_permissions=True
		)
		print(f"  Created Role: {role}")

	doctype = "Employee Group"
	if not frappe.db.exists("DocType", doctype):
		print(f"  Skipped perms, DocType missing: {doctype}")
		return

	# One Custom DocPerm row shadows the whole standard permission block, so copy the
	# standard rows across before adding ours (same trap as setup_chat_manager_role).
	_restore_standard_perms(doctype)

	if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
		print(f"  Custom DocPerm exists: {doctype} / {role}")
		return

	frappe.get_doc(
		{
			"doctype": "Custom DocPerm",
			"parent": doctype,
			"parenttype": "DocType",
			"parentfield": "permissions",
			"role": role,
			"permlevel": 0,
			"read": 1,
			"write": 1,
			"create": 1,
			"report": 1,
		}
	).insert(ignore_permissions=True)
	frappe.clear_cache(doctype=doctype)
	print(f"  Created Custom DocPerm: {doctype} / {role}")


def setup_project_access_permissions():
	"""Restrict Projects User to its own documents so group sharing decides the rest.

	Stock `project.json` / `task.json` give Projects User a blanket `read`, which is why a
	user today either sees every project or none. With `if_owner` the role sees only what it
	created, and `frappe.share` adds back what is shared with the user or their group —
	db_query's `requires_owner_constraint` branch fetches shared documents specifically for
	this combination.

	`if_owner` rather than dropping `read`: with no read at all db_query takes the
	`only_if_shared` path, which throws "No permission to read" instead of showing an empty
	list to someone who has nothing shared yet.

	`_restore_standard_perms` only runs on the first pass. It de-duplicates on
	`(role, permlevel, if_owner)`, so once `if_owner` is flipped to 1 the standard row looks
	missing and gets re-inserted with `if_owner = 0` — every later deploy would add another
	duplicate, and an unrestricted row silently restores blanket read."""
	role = "Projects User"

	for doctype in ("Project", "Task"):
		if not frappe.db.exists("DocType", doctype):
			continue

		if not frappe.db.exists("Custom DocPerm", {"parent": doctype}):
			_restore_standard_perms(doctype)

		rows = frappe.get_all(
			"Custom DocPerm",
			filters={"parent": doctype, "role": role, "permlevel": 0},
			pluck="name",
			order_by="creation asc",
		)
		if not rows:
			continue

		# collapse duplicates left behind by earlier runs of this function
		for extra in rows[1:]:
			frappe.delete_doc("Custom DocPerm", extra, force=True, ignore_permissions=True)
			print(f"  {doctype}: removed duplicate Custom DocPerm for {role}")

		if frappe.db.get_value("Custom DocPerm", rows[0], "if_owner"):
			print(f"  {doctype}: {role} already restricted to own documents")
			continue

		frappe.db.set_value("Custom DocPerm", rows[0], "if_owner", 1)
		frappe.clear_cache(doctype=doctype)
		print(f"  {doctype}: {role} restricted to own documents")


def create_additional_attributes_on_serial_no():
	"""Attach the reusable `Additional Attribute Row` table to Serial No.

	The same dict with a different `dt` attaches per-record key/value metadata to any other
	DocType — no new fields, no new code."""
	fields = [
		{
			"dt": "Serial No",
			"fieldname": "additional_attributes",
			"fieldtype": "Table",
			"label": "Additional Attributes",
			"options": "Additional Attribute Row",
			"insert_after": "inspection_status",
			"description": "Per-unit metadata (firmware build, and anything added later)",
		},
	]
	_create_custom_fields(fields)


def create_additional_attributes_on_item():
	"""The same table on Item: what a firmware's «Attributes» mapping writes for the product."""
	fields = [
		{
			"dt": "Item",
			"fieldname": "additional_attributes",
			"fieldtype": "Table",
			"label": "Additional Attributes",
			"options": "Additional Attribute Row",
			"insert_after": "serial_no_series",
			"description": "Per-product metadata (the firmware last flashed, and anything added later)",
		},
	]
	_create_custom_fields(fields)


def create_additional_attributes_on_intake():
	"""Attach the same reusable table to the documents that bring serial numbers into stock.

	The receiving clerk types the values on the `Purchase Receipt`; they are copied onto every
	`Serial and Batch Bundle` the receipt generates and from there onto every serial. The table
	sits on the receipt, not on its item rows, because a child table inside a child table is not
	something Frappe renders.

	The bundle carries the same table, which doubles as the per-item override (open the bundle
	from the row) and covers the paths that never see a Purchase Receipt at all — the selector
	dialog, the CSV import and the scanner."""
	fields = [
		{
			"dt": "Purchase Receipt",
			"fieldname": "additional_attributes_section",
			"fieldtype": "Section Break",
			"label": "Additional Attributes",
			"insert_after": "items",
			"collapsible": 1,
		},
		{
			"dt": "Purchase Receipt",
			"fieldname": "additional_attributes",
			"fieldtype": "Table",
			"label": "Additional Attributes",
			"options": "Additional Attribute Row",
			"insert_after": "additional_attributes_section",
			"description": "Applied to every serial number this receipt brings in",
		},
		{
			"dt": "Serial and Batch Bundle",
			"fieldname": "additional_attributes",
			"fieldtype": "Table",
			"label": "Additional Attributes",
			"options": "Additional Attribute Row",
			"insert_after": "entries",
			"description": "Applied to every serial number in this bundle on submit",
		},
	]
	_create_custom_fields(fields)


def seed_firmware_additional_attribute():
	"""Seed the «Прошивка» attribute and its known builds.

	Data records, not code: Ukrainian on purpose, and users add further builds from the desk
	without a deploy."""
	if not frappe.db.exists("DocType", "Additional Attribute"):
		return

	attribute = "Прошивка"
	if not frappe.db.exists("Additional Attribute", attribute):
		frappe.get_doc(
			{
				"doctype": "Additional Attribute",
				"attribute_name": attribute,
				"description": "Версія прошивки, встановлена на конкретному екземплярі",
			}
		).insert(ignore_permissions=True)
		print(f"  Created Additional Attribute: {attribute}")

	values = [
		("32 біт стара", "32O"),
		("32 біт нова", "32N"),
		("16 біт стара", "16O"),
		("16 біт нова", "16N"),
	]
	for value, abbr in values:
		if frappe.db.exists("Additional Attribute Value", {"attribute": attribute, "value": value}):
			continue
		frappe.get_doc(
			{
				"doctype": "Additional Attribute Value",
				"attribute": attribute,
				"value": value,
				"abbr": abbr,
			}
		).insert(ignore_permissions=True)
		print(f"  Created Additional Attribute Value: {attribute} / {value}")


def seed_packing_additional_attribute():
	"""Seed the «Упаковка» attribute that `erpnext.manufacturing.packing` writes on packed serials.

	A note for the scanner and the serial's history (which box, how many in it); the warehouse,
	not this attribute, decides whether a unit can be sold."""
	if not frappe.db.exists("DocType", "Additional Attribute"):
		return

	attribute = "Упаковка"
	if not frappe.db.exists("Additional Attribute", attribute):
		frappe.get_doc(
			{
				"doctype": "Additional Attribute",
				"attribute_name": attribute,
				"description": "Ставиться при закритті коробки; склад, а не цей атрибут, вирішує чи можна продавати",
			}
		).insert(ignore_permissions=True)
		print(f"  Created Additional Attribute: {attribute}")

	if not frappe.db.exists("Additional Attribute Value", {"attribute": attribute, "value": "Упаковано"}):
		frappe.get_doc(
			{
				"doctype": "Additional Attribute Value",
				"attribute": attribute,
				"value": "Упаковано",
				"abbr": "PK",
			}
		).insert(ignore_permissions=True)
		print(f"  Created Additional Attribute Value: {attribute} / Упаковано")


def add_serial_attributes_shortcut():
	"""Put the «Serial Attributes» page on the Stock workspace.

	Added at runtime instead of editing the stock workspace JSON — that file is upstream's and
	every edit to it is a merge conflict."""
	if not frappe.db.exists("Workspace", "Stock") or not frappe.db.exists("Page", "serial-attributes"):
		return

	label = "Атрибути серійних номерів"
	workspace = frappe.get_doc("Workspace", "Stock")
	if any(s.link_to == "serial-attributes" for s in workspace.shortcuts):
		return

	workspace.append(
		"shortcuts", {"label": label, "type": "Page", "link_to": "serial-attributes", "color": "Blue"}
	)

	content = json.loads(workspace.content or "[]")
	content.append({"id": "serialAttributes", "type": "shortcut", "data": {"shortcut_name": label, "col": 3}})
	workspace.content = json.dumps(content)

	workspace.save(ignore_permissions=True)
	print("  Added Stock workspace shortcut: Serial Attributes")


def setup_serial_no_write_for_stock_user():
	"""Let plain stock users fill in serial attributes.

	The «Атрибути серійних номерів» page writes `Additional Attribute Row` children onto the
	Serial No document, so it needs write on Serial No — stock upstream grants Stock User
	read only. Granted as a Custom DocPerm (`setup_custom_perms` copies the standard rules
	first, so Item Manager / Stock Manager keep theirs)."""
	from frappe.permissions import add_permission, update_permission_property

	doctype = "Serial No"
	role = "Stock User"

	if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
		add_permission(doctype, role, 0)

	for ptype in ("read", "write"):
		update_permission_property(doctype, role, 0, ptype, 1, validate=False)

	print(f"  Granted write on {doctype} to {role}")
	frappe.clear_cache()


def create_callmebot_fields():
	"""Per-user CallMeBot credentials on Notification Settings.

	Notification Settings is already the per-user notification preferences document (its name is
	the user id), and every user may read/write their own via its `has_permission`. WhatsApp is
	just one more delivery channel, so the fields belong next to the existing system/email
	toggles rather than on User."""
	fields = [
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_section",
			"fieldtype": "Section Break",
			"label": "WhatsApp Notifications (CallMeBot)",
			"insert_after": "energy_points_system_notifications",
			"description": "Mirror desk notifications to WhatsApp through the free CallMeBot relay",
		},
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_enabled",
			"fieldtype": "Check",
			"label": "Send notifications to WhatsApp",
			"insert_after": "callmebot_section",
		},
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_phone",
			"fieldtype": "Data",
			"label": "CallMeBot Phone",
			"insert_after": "callmebot_enabled",
			"depends_on": "eval:doc.callmebot_enabled",
			"mandatory_depends_on": "eval:doc.callmebot_enabled",
			"description": "Phone number with country code, digits only (for example 380636400706)",
		},
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_column",
			"fieldtype": "Column Break",
			"insert_after": "callmebot_phone",
		},
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_api_key",
			"fieldtype": "Password",
			"label": "CallMeBot API Key",
			"insert_after": "callmebot_column",
			"depends_on": "eval:doc.callmebot_enabled",
			"mandatory_depends_on": "eval:doc.callmebot_enabled",
			"no_copy": 1,
			"description": "Key sent back by the bot after you activate it from your phone",
		},
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_status",
			"fieldtype": "Select",
			"label": "CallMeBot Status",
			"options": "\nActive\nPaused\nInvalid API Key",
			"insert_after": "callmebot_api_key",
			"depends_on": "eval:doc.callmebot_enabled && doc.callmebot_status",
			"read_only": 1,
			"no_copy": 1,
			"description": "Result of the last message sent to WhatsApp",
		},
		{
			"dt": "Notification Settings",
			"fieldname": "callmebot_alerted_on",
			"fieldtype": "Datetime",
			"label": "CallMeBot Alerted On",
			"insert_after": "callmebot_status",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
		},
	]
	_create_custom_fields(fields)
	_migrate_callmebot_keys_to_auth()


def _migrate_callmebot_keys_to_auth():
	"""Move keys stored while `callmebot_api_key` was a plain Data field into `__Auth`.

	A Password field keeps only a `*****` dummy in its own column, so any row still holding a
	real key is one written before the fieldtype change. Encrypt it and blank out the column."""
	if not frappe.db.has_column("Notification Settings", "callmebot_api_key"):
		return

	from frappe.utils.password import set_encrypted_password

	rows = frappe.db.sql(
		"""select name, callmebot_api_key from `tabNotification Settings`
		where ifnull(callmebot_api_key, '') != '' and callmebot_api_key not rlike '^[*]+$'""",
		as_dict=True,
	)
	for row in rows:
		key = (row.callmebot_api_key or "").strip()
		if not key:
			continue
		set_encrypted_password("Notification Settings", row.name, key, "callmebot_api_key")
		frappe.db.set_value(
			"Notification Settings", row.name, "callmebot_api_key", "*" * len(key), update_modified=False
		)

	if rows:
		print(f"  Encrypted {len(rows)} CallMeBot API key(s) into __Auth")


def setup_employee_notification_channels():
	"""Which channels reach the employee away from the desk — WhatsApp (CallMeBot), mobile app.

	A stored copy maintained by `erpnext.crm.notification_channels`, so the Employee list can
	show and filter who has no channel at all."""
	from erpnext.crm.notification_channels import LABELS, sync_all

	_create_custom_fields(
		[
			{
				"dt": "Employee",
				"fieldname": "notification_channels",
				"fieldtype": "Select",
				"label": "Notification Channels",
				"options": "\n" + "\n".join(LABELS),
				"insert_after": "user_id",
				"read_only": 1,
				"no_copy": 1,
				"in_list_view": 1,
				"in_standard_filter": 1,
				"depends_on": "eval:doc.user_id",
				"description": "Channels that reach the employee outside ERPNext: WhatsApp (CallMeBot) and mobile app push",
			},
		]
	)
	sync_all()


CALLMEBOT_HELP_ROUTE = "docs/whatsapp-notifications"


def setup_callmebot_default_settings():
	"""Initialize CallMeBot Settings Single DocType with standard privacy templates."""
	if not frappe.db.exists("DocType", "CallMeBot Settings"):
		return

	try:
		settings = frappe.get_doc("CallMeBot Settings")
		modified = False

		if not settings.default_message:
			settings.default_message = "У вас нове сповіщення у ERPnext"
			settings.privacy_mode = 1
			settings.include_link = 1
			modified = True

		if not settings.templates:
			settings.append(
				"templates",
				{
					"notification_type": "Assignment",
					"template": "На вас призначено нове завдання",
					"include_link": 1,
				},
			)
			settings.append(
				"templates",
				{
					"notification_type": "Mention",
					"template": "Вас згадали у коментарі",
					"include_link": 1,
				},
			)
			settings.append(
				"templates",
				{
					"notification_type": "Share",
					"template": "Вам надано доступ до документу",
					"include_link": 1,
				},
			)
			modified = True

		# the help page users are sent to when CallMeBot stops delivering; only where it is written
		if not settings.get("help_url") and frappe.db.exists(
			"Wiki Document", {"route": CALLMEBOT_HELP_ROUTE, "is_published": 1}
		):
			settings.help_url = f"/{CALLMEBOT_HELP_ROUTE}"
			modified = True

		if modified:
			settings.save(ignore_permissions=True)
			print("  Initialized CallMeBot Settings default privacy templates")
	except Exception as e:
		print(f"  Warning: could not initialize CallMeBot Settings: {e}")


PAYROLL_UA_CARD_LABELS = ("Payroll UA", "Payrol UA")
PAYROLL_UA_CARD = "Payrol UA"
PAYROLL_UA_BLOCK_ID = "payrollUaCard"
# (заголовок, тип, куди) — табель відкривається сторінкою, решта доктайпами.
PAYROLL_UA_LINKS = (
	("Salary Advance", "DocType", "Salary Advance"),
	("Payroll Sheet", "DocType", "Payroll Sheet"),
	("Management Payroll Sheet", "DocType", "Management Payroll Sheet"),
	("Salary Change", "DocType", "Salary Change"),
	("Attendance Sheet", "Page", "attendance-sheet"),
	("Salary Approval", "DocType", "Salary Approval"),
	("Payroll Tax Settings", "DocType", "Payroll Tax Settings"),
)

# Помилково додані посилання прибираються з картки, інакше вони лишаються на робочих сайтах.
PAYROLL_UA_DROP = ("Attendance Sheet Approval",)


def setup_payroll_ua_workspace_card():
	"""Тримає картку «Зарплата» на робочому просторі HR повною.

	Простір редагується в десктопі, тож його копія в базі з репозиторієм уже не синхронізується —
	картка доповнюється тут, ідемпотентно: наявні посилання лишаються, бракуючі дописуються
	в кінець картки."""
	if not frappe.db.exists("Workspace", "HR"):
		return

	workspace = frappe.get_doc("Workspace", "HR")
	links = list(workspace.links)
	start = next(
		(
			index
			for index, link in enumerate(links)
			if link.type == "Card Break" and link.label in PAYROLL_UA_CARD_LABELS
		),
		None,
	)

	if start is None:
		start = len(links)
		links.append(frappe._dict(type="Card Break", label=PAYROLL_UA_CARD, link_count=0, hidden=0))

	# Кінець картки — наступний розділювач: посилання дописуються всередину неї, а не в хвіст
	# усього простору, інакше вони опиняться в чужій картці.
	end = next(
		(index for index in range(start + 1, len(links)) if links[index].type == "Card Break"),
		len(links),
	)
	dropped = [
		link for link in links[start + 1 : end] if link.type == "Link" and link.link_to in PAYROLL_UA_DROP
	]
	for link in dropped:
		links.remove(link)

	end -= len(dropped)
	present = {link.link_to for link in links[start + 1 : end] if link.type == "Link"}
	missing = [
		(label, link_type, link_to)
		for label, link_type, link_to in PAYROLL_UA_LINKS
		if link_to not in present
		and (link_type != "DocType" or frappe.db.exists("DocType", link_to))
		and (link_type != "Page" or frappe.db.exists("Page", link_to))
	]

	if not (missing or dropped):
		return

	links[end:end] = [
		frappe._dict(
			type="Link",
			label=label,
			link_type=link_type,
			link_to=link_to,
			link_count=0,
			hidden=0,
			onboard=0,
		)
		for label, link_type, link_to in missing
	]

	workspace.set("links", [])
	for index, link in enumerate(links, start=1):
		# Порядок задається наново: перенесені рядки несуть старий `idx`, і з ним картка
		# розсипається на два однакові номери.
		row = workspace.append("links", link)
		row.idx = index

	content = json.loads(workspace.content or "[]")
	if not any(block.get("data", {}).get("card_name") in PAYROLL_UA_CARD_LABELS for block in content):
		content.append(
			{"id": PAYROLL_UA_BLOCK_ID, "type": "card", "data": {"card_name": PAYROLL_UA_CARD, "col": 4}}
		)
		workspace.content = json.dumps(content, separators=(",", ":"), ensure_ascii=False)

	workspace.save(ignore_permissions=True)

	if missing:
		print(f"  Added HR workspace links: {', '.join(label for label, _type, _to in missing)}")

	if dropped:
		print(f"  Removed HR workspace links: {', '.join(link.link_to for link in dropped)}")


# Податок → (назва рахунку, під яким його видно в плані рахунків, рахунок-батько за типом).
PAYROLL_TAX_ACCOUNTS = {
	"ПДФО": "ПДФО до сплати",
	"Військовий збір": "Військовий збір до сплати",
	"ЄСВ (роботодавець)": "ЄСВ до сплати",
}


def setup_payroll_tax_accounts():
	"""Окремий рахунок «до сплати» на кожен зарплатний податок.

	Раніше ПДФО і військовий збір вели на зарплатний пасив разом із самою зарплатою, тож
	борг перед бюджетом ніде не було видно. Рахунки створюються під групою податків компанії
	й прописуються в самі компоненти — далі бухгалтер міняє їх у довіднику."""
	for company in frappe.get_all("Company", pluck="name"):
		parent = _tax_parent_account(company)

		if not parent:
			continue

		payable = frappe.get_cached_value("Company", company, "default_payroll_payable_account")

		for component, account_name in PAYROLL_TAX_ACCOUNTS.items():
			if not frappe.db.exists("Salary Component", component):
				continue

			account = _ensure_tax_account(company, parent, account_name)

			if not account:
				continue

			existing = frappe.db.get_value(
				"Salary Component Account", {"parent": component, "company": company}, ["name", "account"]
			)

			# Свій рахунок бухгалтера не чіпаємо — міняємо лише те, що вело на спільний пасив.
			if existing and existing[1] not in (None, "", payable):
				continue

			if existing:
				frappe.db.set_value("Salary Component Account", existing[0], "account", account)
				print(f"  {component}: account -> {account}")
				continue

			doc = frappe.get_doc("Salary Component", component)
			doc.append("accounts", {"company": company, "account": account})
			doc.save(ignore_permissions=True)
			print(f"  {component}: account set to {account}")


def _tax_parent_account(company):
	"""Група, під якою живуть податкові зобов'язання компанії."""
	return frappe.db.get_value(
		"Account",
		{"company": company, "is_group": 1, "root_type": "Liability", "account_type": "Tax"},
		"name",
	) or frappe.db.get_value(
		"Account",
		{"company": company, "is_group": 1, "root_type": "Liability", "account_name": ["like", "%Поточні%"]},
		"name",
	)


def _ensure_tax_account(company, parent, account_name):
	existing = frappe.db.get_value(
		"Account", {"company": company, "account_name": account_name, "is_group": 0}, "name"
	)

	if existing:
		return existing

	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": account_name,
			"company": company,
			"parent_account": parent,
			"root_type": "Liability",
			"account_type": "Tax",
			"is_group": 0,
		}
	)
	doc.insert(ignore_permissions=True)
	print(f"  Created account: {doc.name}")

	return doc.name


PROCUREMENT_REVIEW_FIELDS = {
	"Buying Settings": [
		{
			"fieldname": "custom_final_approvers",
			"fieldtype": "Table",
			"label": "CEO Approvers",
			"options": "Procurement Final Approver",
			"insert_after": "custom_ceo_approval_threshold",
		},
		{
			"fieldname": "custom_final_approvers_initialized",
			"fieldtype": "Check",
			"hidden": 1,
			"read_only": 1,
			"insert_after": "custom_final_approvers",
		},
	],
	"Consolidated Purchase Order": [
		{
			"fieldname": "custom_final_approvers_snapshot",
			"fieldtype": "Long Text",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "final_approval_count",
		},
		{
			"fieldname": "custom_final_approved_users",
			"fieldtype": "Long Text",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_final_approvers_snapshot",
		},
		{
			"fieldname": "custom_procurement_links_tab",
			"fieldtype": "Tab Break",
			"label": "Procurement Document Links",
			"insert_after": "shipments",
		},
		{
			"fieldname": "custom_procurement_links",
			"fieldtype": "HTML",
			"label": "Procurement Links",
			"insert_after": "custom_procurement_links_tab",
		},
	],
}


def setup_procurement_document_details():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	vat_fields = {}
	for doctype, anchor in (
		("Purchase Invoice", "grand_total"),
		("Payment Request", "grand_total"),
		("Payment Entry", "received_amount"),
	):
		vat_fields[doctype] = [
			{
				"fieldname": "custom_supplier_vat_totals",
				"fieldtype": "HTML",
				"label": "VAT breakdown",
				"insert_after": anchor,
			}
		]
	for doctype, definitions in (
		(
			"Purchase Invoice Item",
			(
				("custom_vat_net_rate", "Price excluding VAT", "rate"),
				("custom_vat_gross_rate", "Price", "custom_vat_net_rate"),
				("custom_vat_gross_amount", "Amount", "amount"),
			),
		),
		(
			"Payment Reference",
			(
				("custom_vat_net_amount", "Amount excluding VAT", "amount"),
				("custom_vat_amount", "VAT", "custom_vat_net_amount"),
			),
		),
		(
			"Payment Entry Reference",
			(
				("custom_vat_net_amount", "Amount excluding VAT", "allocated_amount"),
				("custom_vat_amount", "VAT", "custom_vat_net_amount"),
			),
		),
	):
		vat_fields[doctype] = [
			{
				"fieldname": name,
				"label": label,
				"insert_after": anchor,
				"fieldtype": "Currency",
				"is_virtual": 1,
				"read_only": 1,
				"hidden": 1,
				"precision": "2",
				"columns": 1,
			}
			for name, label, anchor in definitions
		]
	create_custom_fields(vat_fields)

	fields = {
		"Consolidated Purchase Order Item": [
			{
				"fieldname": "custom_rate_excluding_vat",
				"fieldtype": "Currency",
				"options": "",
				"label": "Price excluding VAT",
				"insert_after": "uom",
				"is_virtual": 1,
				"in_list_view": 1,
				"columns": 1,
				"precision": "2",
				"hidden": 1,
				"description": "Calculated from the final price. VAT payers use 20% VAT; other suppliers have no VAT.",
			}
		],
		"Supplier": [
			{
				"fieldname": "custom_is_vat_payer",
				"fieldtype": "Check",
				"label": "VAT Payer",
				"insert_after": "tax_id",
				"default": "0",
			}
		],
		"Consolidated Purchase Order": [
			{
				"fieldname": "custom_vat_totals",
				"fieldtype": "HTML",
				"label": "VAT breakdown",
				"insert_after": "grand_total",
			},
			{
				"fieldname": "custom_has_delivery_note",
				"fieldtype": "Check",
				"label": "Procurement Delivery Note",
				"read_only": 1,
				"allow_on_submit": 1,
				"in_list_view": 1,
				"in_standard_filter": 0,
				"insert_after": "company",
				"hidden": 1,
				"no_copy": 1,
			},
			*[
				{
					"fieldname": fieldname,
					"fieldtype": "Int",
					"label": label,
					"read_only": 1,
					"allow_on_submit": 1,
					"hidden": 1,
					"no_copy": 1,
					"insert_after": "custom_has_delivery_note",
				}
				for fieldname, label in (
					("custom_delivery_note_supplier_count", "Suppliers with Delivery Notes"),
					("custom_delivery_note_supplier_total", "Delivery Note Supplier Count"),
				)
			],
		],
		"Purchase Order": [
			{
				"fieldname": "custom_request_initiator_user",
				"fieldtype": "Link",
				"options": "User",
				"label": "Initiator User",
				"read_only": 1,
				"in_standard_filter": 1,
				"insert_after": "supplier_name",
				"no_copy": 1,
			}
		],
	}
	for doctype, anchor in (
		("Purchase Invoice", "edrpou"),
		("Payment Request", "custom_party_edrpou"),
		("Payment Entry", "custom_party_edrpou"),
	):
		fields[doctype] = [
			{
				"fieldname": "custom_supplier_is_vat_payer",
				"fieldtype": "Check",
				"label": "VAT Payer",
				"read_only": 1,
				"allow_on_submit": 1,
				"insert_after": anchor,
				"depends_on": "eval:doc.supplier"
				if doctype == "Purchase Invoice"
				else "eval:doc.party_type == 'Supplier'",
			}
		]
	fields["Payment Request"] = [
		{
			"fieldname": "custom_party_tax_id",
			"fieldtype": "Data",
			"label": "Tax ID",
			"read_only": 1,
			"insert_after": "party_name",
			"depends_on": "eval:doc.party_type == 'Supplier'",
		},
		{
			"fieldname": "custom_party_edrpou",
			"fieldtype": "Data",
			"label": "EDRPOU Code",
			"read_only": 1,
			"insert_after": "custom_party_tax_id",
			"depends_on": "eval:doc.party_type == 'Supplier'",
		},
	] + fields["Payment Request"]
	create_custom_fields(fields)
	filters = {
		"doc_type": "Consolidated Purchase Order",
		"field_name": "request_initiator_user",
		"property": "in_standard_filter",
	}
	if frappe.db.get_value("Property Setter", filters, "value") != "0":
		make_property_setter(
			"Consolidated Purchase Order", "request_initiator_user", "in_standard_filter", "0", "Check"
		)

	filters = {
		"doc_type": "Consolidated Purchase Order",
		"field_name": "delivery_notes_section",
		"property": "collapsible_depends_on",
	}
	value = "eval:doc.delivery_notes && doc.delivery_notes.length > 0"
	if frappe.db.get_value("Property Setter", filters, "value") != value:
		make_property_setter(
			"Consolidated Purchase Order", "delivery_notes_section", "collapsible_depends_on", value, "Data"
		)

	for fieldname in ("advance_payment_status", "advance_paid"):
		filters = {"doc_type": "Purchase Order", "field_name": fieldname, "property": "report_hide"}
		if frappe.db.get_value("Property Setter", filters, "value") != "1":
			make_property_setter("Purchase Order", fieldname, "report_hide", "1", "Check")


def setup_access_manager_role():
	role = "Access Manager"
	if not frappe.db.exists("Role", role):
		frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
			ignore_permissions=True
		)
		print(f"  Created Role: {role}")


def execute_quiet():
	"""execute() for a deploy that runs while users are on the site: the global cache flushes
	scattered through the steps are collapsed into one at the end, scoped ones still run."""
	clear_cache = frappe.clear_cache

	def scoped_only(user=None, doctype=None):
		if user or doctype:
			clear_cache(user=user, doctype=doctype)

	frappe.clear_cache = scoped_only
	try:
		execute()
	finally:
		frappe.clear_cache = clear_cache
	clear_cache()


COLLEAGUE_EMPLOYEE_LINKS = (
	("Employee Grievance", "employee_responsible"),
	("Exit Interview", "reports_to"),
	("Employee Group Table", "employee"),
	("Delivery Trip", "employee"),
	("Vehicle", "employee"),
	("Vehicle Trip", "employee"),
	("Driver", "employee"),
	("Sales Person", "employee"),
	("Activity Cost", "employee"),
	("Call Log", "call_received_by"),
	("Supplier Scorecard", "employee"),
	("Supplier Scorecard Standing", "employee_link"),
	("Supplier Scorecard Scoring Standing", "employee_link"),
)


def open_colleague_employee_links():
	"""Let a user pick any colleague in these Links to Employee.

	An Employee linked to a User gets a User Permission on its own Employee, and Frappe applies
	it to every Link to Employee: the dropdown offers only the user's own record and a document
	naming a colleague cannot be saved. These fields name a colleague, not the person the
	document belongs to, so they ignore user permissions. The field that says whose document it
	is (`employee`, `raised_by`, ...) keeps them, which is what limits the documents a user sees.
	"""
	for doctype, fieldname in COLLEAGUE_EMPLOYEE_LINKS:
		df = frappe.get_meta(doctype).get_field(fieldname) if frappe.db.exists("DocType", doctype) else None
		if not df or df.options != "Employee" or df.ignore_user_permissions:
			continue
		frappe.make_property_setter(
			{
				"doctype": doctype,
				"fieldname": fieldname,
				"property": "ignore_user_permissions",
				"value": 1,
				"property_type": "Check",
			},
			validate_fields_for_doctype=False,
		)
		print(f"  Ignored user permissions: {doctype}.{fieldname}")


def allow_warehouse_rename():
	"""A warehouse made for one purpose gets a better name later; stock Warehouse forbids the rename."""
	if frappe.get_meta("Warehouse").allow_rename:
		return
	frappe.make_property_setter(
		{
			"doctype": "Warehouse",
			"doctype_or_field": "DocType",
			"property": "allow_rename",
			"value": "1",
			"property_type": "Check",
		},
		validate_fields_for_doctype=False,
	)
	frappe.clear_cache(doctype="Warehouse")


VIEW_LOG_PROPERTIES = (
	(None, "title_field", "reference_name", "Data"),
	("viewed_by", "fieldtype", "Link", "Select"),
	("viewed_by", "options", "User", "Text"),
	("viewed_by", "label", "Who Viewed", "Data"),
	("reference_doctype", "label", "Document Type", "Data"),
	("reference_name", "label", "Document", "Data"),
	("viewed_by", "in_list_view", "1", "Check"),
	("viewed_by", "in_standard_filter", "1", "Check"),
	("reference_doctype", "in_list_view", "1", "Check"),
	("reference_doctype", "in_standard_filter", "1", "Check"),
	("reference_name", "in_standard_filter", "1", "Check"),
)


def setup_view_log_list():
	apply_list_properties("View Log", VIEW_LOG_PROPERTIES)


ACCESS_LOG_PROPERTIES = (
	(None, "title_field", "reference_document", "Data"),
	("reference_document", "label", "Object", "Data"),
	("user", "label", "Who", "Data"),
	("method", "label", "Action", "Data"),
	("export_from", "label", "Source", "Data"),
	("reference_document", "in_list_view", "0", "Check"),
	("reference_document", "in_standard_filter", "0", "Check"),
	("method", "in_list_view", "1", "Check"),
	("file_type", "in_list_view", "1", "Check"),
	("method", "in_standard_filter", "1", "Check"),
	("export_from", "in_standard_filter", "1", "Check"),
	("report_name", "in_standard_filter", "1", "Check"),
	("file_type", "in_standard_filter", "1", "Check"),
)


def setup_access_log_list():
	apply_list_properties("Access Log", ACCESS_LOG_PROPERTIES)


PERMISSION_LOG_PROPERTIES = (
	(None, "title_field", "changes", "Data"),
	("changes", "label", "What Changed", "Data"),
	("changed_by", "label", "Who Changed", "Data"),
	("for_doctype", "label", "Object Type", "Data"),
	("for_document", "label", "Object", "Data"),
	("changed_by", "in_standard_filter", "1", "Check"),
	("status", "in_standard_filter", "1", "Check"),
	("for_doctype", "in_list_view", "0", "Check"),
	("reference_type", "in_list_view", "0", "Check"),
	("reference", "in_list_view", "0", "Check"),
	("reference_type", "in_standard_filter", "0", "Check"),
	("reference", "in_standard_filter", "0", "Check"),
)


def setup_permission_log_list():
	apply_list_properties("Permission Log", PERMISSION_LOG_PROPERTIES)


ACTIVITY_LOG_PROPERTIES = (
	("subject", "label", "Event", "Data"),
	("user", "label", "Who", "Data"),
	("user", "in_list_view", "1", "Check"),
	("ip_address", "in_list_view", "1", "Check"),
	("full_name", "in_list_view", "0", "Check"),
	("user", "in_standard_filter", "1", "Check"),
	("operation", "in_standard_filter", "1", "Check"),
	("status", "in_standard_filter", "1", "Check"),
	("ip_address", "in_standard_filter", "1", "Check"),
)


def setup_activity_log_list():
	apply_list_properties("Activity Log", ACTIVITY_LOG_PROPERTIES)


def apply_list_properties(doctype, properties):
	meta = frappe.get_meta(doctype)
	for fieldname, prop, value, property_type in properties:
		current = (meta if fieldname is None else meta.get_field(fieldname)).get(prop)
		if ("" if current is None else str(current)) == value:
			continue
		frappe.make_property_setter(
			{
				"doctype": doctype,
				"doctype_or_field": "DocType" if fieldname is None else "DocField",
				"fieldname": fieldname,
				"property": prop,
				"value": value,
				"property_type": property_type,
			},
			validate_fields_for_doctype=False,
		)
	frappe.clear_cache(doctype=doctype)


def remove_retired_pages():
	frappe.delete_doc_if_exists("Page", "sensitive-pin-reset")


def make_user_images_public():
	"""Avatars are shown to everyone; a private one writes an Access Log row on every page view."""
	if not frappe.get_meta("User").get_field("user_image").make_attachment_public:
		frappe.make_property_setter(
			{
				"doctype": "User",
				"doctype_or_field": "DocField",
				"fieldname": "user_image",
				"property": "make_attachment_public",
				"value": "1",
				"property_type": "Check",
			},
			validate_fields_for_doctype=False,
		)
		frappe.clear_cache(doctype="User")
	private_images = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "User", "attached_to_field": "user_image", "is_private": 1},
		pluck="name",
	)
	for name in private_images:
		file = frappe.get_doc("File", name)
		file.is_private = 0
		try:
			file.save(ignore_permissions=True)
		except (FileNotFoundError, FileExistsError):
			frappe.clear_last_message()


def create_commercial_offer_company_fields():
	fields = [
		{
			"dt": "Company",
			"fieldname": "commercial_offer_section",
			"fieldtype": "Section Break",
			"label": "Commercial Offer",
			"insert_after": "company_logo",
			"collapsible": 1,
		},
		{
			"dt": "Company",
			"fieldname": "offer_logo",
			"fieldtype": "Attach Image",
			"label": "Commercial Offer Logo",
			"insert_after": "commercial_offer_section",
		},
		{
			"dt": "Company",
			"fieldname": "offer_stamp",
			"fieldtype": "Attach Image",
			"label": "Commercial Offer Stamp and Signature",
			"insert_after": "offer_logo",
		},
		{
			"dt": "Company",
			"fieldname": "offer_header_text",
			"fieldtype": "Small Text",
			"label": "Commercial Offer Header Text",
			"insert_after": "offer_stamp",
			"description": "Company name, registration code, IBAN and bank; one line per row",
		},
	]
	_create_custom_fields(fields)


def create_production_tabs():
	_create_custom_fields(
		[
			field
			for doctype, after in (("Work Order", "amended_from"), ("Sales Order", "party_account_currency"))
			for field in (
				{
					"dt": doctype,
					"fieldname": "production_tab",
					"fieldtype": "Tab Break",
					"label": "Production",
					"insert_after": after,
					"depends_on": "eval:doc.docstatus === 1",
				},
				{
					"dt": doctype,
					"fieldname": "production_html",
					"fieldtype": "HTML",
					"label": "Production",
					"insert_after": "production_tab",
				},
			)
		]
	)


def sort_quality_inspections_newest_first():
	"""The list opened with the oldest inspection on top; a Property Setter keeps the stock JSON intact."""
	frappe.make_property_setter(
		{
			"doctype": "Quality Inspection",
			"doctype_or_field": "DocType",
			"property": "sort_order",
			"value": "DESC",
			"property_type": "Data",
		},
		validate_fields_for_doctype=False,
	)


def create_project_board_fields():
	"""Definition of Done and pause log on Task, task link on Stock Entry (Project Board)."""
	fields = [
		{
			"dt": "Task",
			"fieldname": "custom_deadline",
			"fieldtype": "Date",
			"label": "Deadline",
			"insert_after": "exp_end_date",
			"description": "Committed deadline. Subtasks planned past it stretch the expected end; the excess shows as overrun on the Project Board.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_after_task",
			"fieldtype": "Link",
			"options": "Task",
			"label": "Starts After",
			"insert_after": "custom_deadline",
			"description": "This task can start only when that task is completed.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_dod_section",
			"fieldtype": "Section Break",
			"label": "Definition of Done",
			"insert_after": "depends_on_tasks",
		},
		{
			"dt": "Task",
			"fieldname": "custom_dod",
			"fieldtype": "Table",
			"options": "Task DoD Item",
			"label": "Definition of Done",
			"insert_after": "custom_dod_section",
			"description": "The task is completed when every item is done. A Task item creates a subtask.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_dod_done",
			"fieldtype": "Int",
			"label": "DoD Items Done",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_dod",
		},
		{
			"dt": "Task",
			"fieldname": "custom_dod_total",
			"fieldtype": "Int",
			"label": "DoD Items",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_dod_done",
		},
		{
			"dt": "Task",
			"fieldname": "custom_pause_section",
			"fieldtype": "Section Break",
			"label": "Pauses",
			"collapsible": 1,
			"insert_after": "custom_dod_total",
		},
		{
			"dt": "Task",
			"fieldname": "custom_is_paused",
			"fieldtype": "Check",
			"label": "Paused",
			"read_only": 1,
			"no_copy": 1,
			"in_standard_filter": 1,
			"insert_after": "custom_pause_section",
		},
		{
			"dt": "Task",
			"fieldname": "custom_pauses",
			"fieldtype": "Table",
			"options": "Task Pause",
			"label": "Pause Log",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_is_paused",
		},
		{
			"dt": "Task",
			"fieldname": "custom_hold_reason",
			"fieldtype": "Link",
			"options": "Task Pause Reason",
			"label": "Hold Reason",
			"hidden": 1,
			"no_copy": 1,
			"insert_after": "custom_pauses",
			"description": "Why the task is Awaiting Info or Blocked. Asked when the status is changed.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_hold_comment",
			"fieldtype": "Small Text",
			"label": "Hold Comment",
			"hidden": 1,
			"no_copy": 1,
			"insert_after": "custom_hold_reason",
		},
		{
			"dt": "Task",
			"fieldname": "custom_expense_section",
			"fieldtype": "Section Break",
			"label": "Expenses",
			"collapsible": 1,
			"insert_after": "custom_hold_comment",
		},
		{
			"dt": "Task",
			"fieldname": "custom_expenses",
			"fieldtype": "Table",
			"options": "Task Expense",
			"label": "Expenses",
			"insert_after": "custom_expense_section",
			"description": "Consumables and other costs written off to the task. The price is fixed when the row is added.",
		},
		{
			"dt": "Project",
			"fieldname": "custom_is_billable",
			"fieldtype": "Check",
			"label": "Billable",
			"insert_after": "is_active",
			"description": "Salary of the time people log on the tasks is counted as the project's cost. New tasks of the project start with the same mark.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_is_billable",
			"fieldtype": "Check",
			"label": "Billable",
			"insert_after": "priority",
			"in_standard_filter": 1,
			"description": "Salary of the time people log on this task is counted as its cost.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_expected_section",
			"fieldtype": "Section Break",
			"label": "Expected Salary",
			"collapsible": 1,
			"insert_after": "custom_expenses",
		},
		{
			"dt": "Task",
			"fieldname": "custom_expected_salary",
			"fieldtype": "Currency",
			"label": "Expected Salary",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_expected_section",
			"description": "Worked out once while the task is New, from the people assigned and the task dates. Never recalculated.",
		},
		{
			"dt": "Task",
			"fieldname": "custom_expected_on",
			"fieldtype": "Datetime",
			"label": "Expected Salary Calculated On",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_expected_salary",
		},
		{
			"dt": "Task",
			"fieldname": "custom_expected_cost",
			"fieldtype": "Table",
			"options": "Task Expected Cost",
			"label": "Expected Salary by Person",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_expected_on",
		},
		{
			"dt": "Task",
			"fieldname": "custom_work_section",
			"fieldtype": "Section Break",
			"label": "Work Time",
			"insert_after": "custom_expected_cost",
		},
		{
			"dt": "Task",
			"fieldname": "custom_work_html",
			"fieldtype": "HTML",
			"label": "Work Time",
			"insert_after": "custom_work_section",
		},
		{
			"dt": "Stock Entry",
			"fieldname": "custom_task",
			"fieldtype": "Link",
			"options": "Task",
			"label": "Task",
			"in_standard_filter": 1,
			"insert_after": "project",
		},
	]
	_create_custom_fields(fields)

	for reason in (
		"Очікуємо комплектуючі",
		"Очікуємо рішення",
		"Очікуємо оплату",
		"Немає ресурсу",
		"Інше",
	):
		if not frappe.db.exists("Task Pause Reason", reason):
			frappe.get_doc({"doctype": "Task Pause Reason", "reason_name": reason, "is_active": 1}).insert(
				ignore_permissions=True
			)
