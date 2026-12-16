import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

PURCHASE_RECEIPT_TTN_FIELDS = (
	"custom_ttn_section",
	"custom_delivery_method",
	"custom_ttn_column",
	"custom_waybill_number",
	"custom_ttn_files",
)

CUSTOM_FIELDS = {
	"Bank": [
		{
			"fieldname": "custom_nbu_code",
			"fieldtype": "Data",
			"label": "NBU Bank Code",
			"insert_after": "swift_number",
			"allow_in_quick_entry": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"unique": 1,
		},
	],
	"Buying Settings": [
		{
			"fieldname": "custom_procurement_approval_section",
			"fieldtype": "Section Break",
			"label": "Procurement Approval",
			"insert_after": "fixed_email",
		},
		{
			"fieldname": "custom_ceo_approval_threshold",
			"fieldtype": "Currency",
			"label": "CEO Approval Threshold",
			"default": "15000",
			"reqd": 1,
			"insert_after": "custom_procurement_approval_section",
		},
		{
			"fieldname": "custom_final_approver_1",
			"fieldtype": "Link",
			"label": "CEO Approver 1",
			"hidden": 1,
			"options": "User",
			"insert_after": "custom_ceo_approval_threshold",
		},
		{
			"fieldname": "custom_procurement_approval_column",
			"hidden": 1,
			"fieldtype": "Column Break",
			"insert_after": "custom_final_approver_1",
		},
		{
			"fieldname": "custom_final_approver_2",
			"fieldtype": "Link",
			"label": "CEO Approver 2",
			"hidden": 1,
			"options": "User",
			"insert_after": "custom_procurement_approval_column",
		},
	],
	"Material Request": [
		{
			"fieldname": "custom_procurement_comment",
			"fieldtype": "Text Editor",
			"label": "Коментар",
			"insert_after": "items",
		},
		{
			"fieldname": "custom_procurement_participants",
			"fieldtype": "Small Text",
			"label": "Procurement Participants",
			"read_only": 1,
			"no_copy": 1,
			"hidden": 1,
			"insert_after": "per_received",
		},
		{
			"fieldname": "custom_procurement_completion_status",
			"fieldtype": "Select",
			"label": "Procurement Status",
			"options": "Підготовка\nПогодження\nОчікує оплату\nОчікує надходження\nОчікуються видаткові накладні\nЗавершено",
			"default": "Підготовка",
			"read_only": 1,
			"no_copy": 1,
			"in_standard_filter": 1,
			"insert_after": "custom_procurement_participants",
		},
		{
			"fieldname": "custom_consolidated_purchase_orders_section",
			"fieldtype": "Section Break",
			"label": "Зведені замовлення на придбання",
			"insert_after": "custom_procurement_comment",
		},
		{
			"fieldname": "custom_consolidated_purchase_orders_html",
			"fieldtype": "HTML",
			"label": "Зведені замовлення на придбання",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_consolidated_purchase_orders_section",
		},
		{
			"fieldname": "custom_procurement_initiator_user",
			"fieldtype": "Link",
			"label": "Material Request Initiator",
			"options": "User",
			"default": "__user",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_task",
		},
		{
			"fieldname": "custom_items_already_purchased",
			"fieldtype": "Check",
			"label": "Items Already Purchased",
			"insert_after": "custom_procurement_initiator_user",
		},
		{
			"fieldname": "custom_prepaid_purchase_note",
			"fieldtype": "Small Text",
			"label": "Prepaid Purchase Note",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.custom_items_already_purchased",
			"insert_after": "custom_items_already_purchased",
		},
		{
			"fieldname": "custom_purchase_receipts_section",
			"fieldtype": "Section Break",
			"label": "Purchase Receipt Files",
			"depends_on": "eval:doc.custom_items_already_purchased",
			"insert_after": "set_warehouse",
		},
		{
			"fieldname": "custom_purchase_receipts",
			"fieldtype": "Table",
			"label": "Purchase Receipt Files",
			"options": "Consolidated Purchase Supplier Invoice",
			"depends_on": "eval:doc.custom_items_already_purchased",
			"mandatory_depends_on": "eval:doc.custom_items_already_purchased",
			"insert_after": "custom_purchase_receipts_section",
		},
	],
	"Purchase Order": [
		{
			"fieldname": "custom_procurement_participants",
			"fieldtype": "Small Text",
			"label": "Procurement Participants",
			"read_only": 1,
			"no_copy": 1,
			"hidden": 1,
			"insert_after": "per_received",
		},
		{
			"fieldname": "custom_procurement_completion_status",
			"fieldtype": "Select",
			"label": "Procurement Status",
			"options": "Підготовка\nПогодження\nОчікує оплату\nОчікує надходження\nОчікуються видаткові накладні\nЗавершено",
			"default": "Підготовка",
			"read_only": 1,
			"no_copy": 1,
			"in_standard_filter": 1,
			"insert_after": "custom_procurement_participants",
		},
		{
			"fieldname": "custom_consolidated_purchase_order",
			"fieldtype": "Link",
			"label": "Consolidated Purchase Order",
			"options": "Consolidated Purchase Order",
			"read_only": 1,
			"no_copy": 1,
			"in_standard_filter": 1,
			"insert_after": "supplier_name",
		},
		{
			"fieldname": "custom_items_already_purchased",
			"fieldtype": "Check",
			"label": "Items Already Purchased",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_consolidated_purchase_order",
		},
		{
			"fieldname": "custom_prepaid_purchase_note",
			"fieldtype": "Small Text",
			"label": "Prepaid Purchase Note",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.custom_items_already_purchased",
			"insert_after": "custom_items_already_purchased",
		},
		{
			"fieldname": "custom_supplier_delivery_notes_html",
			"fieldtype": "HTML",
			"label": "Supplier Delivery Notes",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_prepaid_purchase_note",
		},
	],
	"Purchase Order Item": [
		{
			"fieldname": "custom_consolidated_purchase_order_item",
			"fieldtype": "Data",
			"label": "Consolidated Purchase Order Item",
			"read_only": 1,
			"no_copy": 1,
			"hidden": 1,
			"insert_after": "material_request_item",
		},
	],
	"Purchase Invoice Item": [
		{
			"fieldname": "responsible_employee",
			"fieldtype": "Link",
			"label": "Target Responsible Employee",
			"options": "Employee",
			"insert_after": "warehouse",
			"in_list_view": 1,
			"columns": 2,
			"ignore_user_permissions": 1,
		},
	],
	"Purchase Invoice": [
		{
			"fieldname": "custom_set_responsible_employee",
			"fieldtype": "Link",
			"label": "Target Responsible Employee",
			"options": "Employee",
			"ignore_user_permissions": 1,
			"no_copy": 1,
			"insert_after": "due_date",
		},
		{
			"fieldname": "custom_consolidated_purchase_order",
			"fieldtype": "Link",
			"label": "Consolidated Purchase Order",
			"options": "Consolidated Purchase Order",
			"read_only": 1,
			"no_copy": 1,
			"in_standard_filter": 1,
			"insert_after": "supplier_name",
		},
		{
			"fieldname": "custom_supplier_invoice_files_html",
			"fieldtype": "HTML",
			"label": "Supplier Invoice Files",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "bill_date",
		},
		{
			"fieldname": "custom_supplier_requisites_validation_section",
			"fieldtype": "Section Break",
			"label": "Supplier Details Verification",
			"insert_after": "custom_supplier_invoice_files_html",
		},
		{
			"fieldname": "custom_supplier_requisites_validation_html",
			"fieldtype": "HTML",
			"label": "Supplier Details Verification",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_supplier_requisites_validation_section",
		},
		{
			"fieldname": "custom_supplier_requisites_manual_confirmation",
			"fieldtype": "Check",
			"label": "Supplier details checked manually",
			"default": "0",
			"no_copy": 1,
			"insert_after": "custom_supplier_requisites_validation_html",
		},
		{
			"fieldname": "custom_paid_outside_company",
			"fieldtype": "Check",
			"label": "Payer",
			"read_only": 1,
			"no_copy": 1,
			"in_list_view": 1,
			"in_standard_filter": 1,
			"insert_after": "custom_consolidated_purchase_order",
		},
		{
			"fieldname": "custom_external_payer",
			"fieldtype": "Link",
			"label": "Paid by Initiator",
			"options": "User",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.custom_paid_outside_company",
			"insert_after": "custom_paid_outside_company",
		},
		{
			"fieldname": "custom_external_payment_note",
			"fieldtype": "Small Text",
			"label": "External Payment Note",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.custom_paid_outside_company",
			"insert_after": "custom_external_payer",
		},
	],
	"Payment Request": [
		{
			"fieldname": "custom_supplier_requisites_validation_section",
			"fieldtype": "Section Break",
			"label": "Supplier Details Verification",
			"insert_after": "iban",
		},
		{
			"fieldname": "custom_supplier_requisites_validation_html",
			"fieldtype": "HTML",
			"label": "Supplier Details Verification",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_supplier_requisites_validation_section",
		},
		{
			"fieldname": "custom_supplier_requisites_manual_confirmation",
			"fieldtype": "Check",
			"label": "Supplier details checked manually",
			"default": "0",
			"no_copy": 1,
			"insert_after": "custom_supplier_requisites_validation_html",
		},
	],
	"Payment Entry": [
		{
			"fieldname": "custom_supplier_requisites_validation_section",
			"fieldtype": "Section Break",
			"label": "Supplier Details Verification",
			"insert_after": "custom_supplier_invoice_files_html",
		},
		{
			"fieldname": "custom_supplier_requisites_validation_html",
			"fieldtype": "HTML",
			"label": "Supplier Details Verification",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "custom_supplier_requisites_validation_section",
		},
		{
			"fieldname": "custom_supplier_requisites_manual_confirmation",
			"fieldtype": "Check",
			"label": "Supplier details checked manually",
			"default": "0",
			"no_copy": 1,
			"insert_after": "custom_supplier_requisites_validation_html",
		},
	],
}

LEGACY_CLIENT_SCRIPT_NAME = "Закупівлі: погодження замовлення на придбання"
CLIENT_SCRIPT_NAME = "Закупівлі: погодження зведеного замовлення на придбання"
CLIENT_SCRIPT = r"""
frappe.ui.form.on("Consolidated Purchase Order", {
	before_workflow_action(frm) {
		const action = frm.selected_workflow_action;
		const actionsRequiringReason = [
			"Погодити за всіх CEO",
			"Повернути на доопрацювання",
			"Відхилити",
			"Відкликати на доопрацювання",
		];

		if (!actionsRequiringReason.includes(action)) {
			return;
		}

		return new Promise((resolve, reject) => {
			let confirmed = false;
			const dialog = new frappe.ui.Dialog({
				title: __("Reason"),
				fields: [
					{
						fieldname: "reason",
						fieldtype: "Small Text",
						label: __("Reason"),
						reqd: 1,
					},
				],
				primary_action_label: __("Confirm"),
				primary_action(values) {
					const reason = (values.reason || "").trim();
					if (!reason) {
						frappe.msgprint(__("Enter the reason for the decision."));
						return;
					}

					confirmed = true;
					frm.doc.workflow_action_reason = reason;
					frappe.dom.freeze();
					dialog.hide();
					resolve();
				},
			});

			dialog.$wrapper.on("hidden.bs.modal", () => {
				if (!confirmed) {
					frm.selected_workflow_action = null;
					reject();
				}
			});
			frappe.dom.unfreeze();
			dialog.show();
		});
	},
});
""".strip()

MATERIAL_REQUEST_CLIENT_SCRIPT_NAME = "Закупівлі: дії замовлення матеріалів лише для закупівельника"
MATERIAL_REQUEST_CLIENT_SCRIPT = r"""
frappe.ui.form.on("Material Request", {
	setup(frm) {
		const fileField = frappe.meta.get_docfield(
			"Consolidated Purchase Supplier Invoice",
			"invoice_document",
			frm.doc.name
		);
		fileField.formatter = (value, df, options, doc) => {
			const fileName = value || get_purchase_receipt_file_name(doc.invoice_pdf);
			if (!fileName || !doc.invoice_pdf) return "";
			return `<a href="${frappe.utils.escape_html(doc.invoice_pdf)}" target="_blank">${frappe.utils.escape_html(
				fileName
			)}</a>`;
		};
	},

	refresh(frm) {
		configure_purchase_receipts_grid(frm);
		setTimeout(() => configure_purchase_receipts_grid(frm), 100);
		render_consolidated_purchase_orders(frm);
		if (frappe.session.user === "Administrator" || frappe.user_roles.includes("Закупівельник")) {
			restrict_duplicate_consolidated_order(frm);
			return;
		}

		const restrictedActions = [
			"Purchase Order",
			"Request for Quotation",
			"Supplier Quotation",
		];
		setTimeout(() => {
			for (const action of restrictedActions) {
				frm.remove_custom_button(__(action), __("Create"));
			}
		}, 0);
	},

	custom_items_already_purchased(frm) {
		frm.set_value(
			"custom_prepaid_purchase_note",
			frm.doc.custom_items_already_purchased
				? __(
					"The materials have already been purchased. Review the attached receipts and verify suppliers and prices."
				)
				: null
		);
	},
});

frappe.ui.form.on("Consolidated Purchase Supplier Invoice", {
	invoice_pdf(frm, cdt, cdn) {
		if (frm.doctype !== "Material Request") return;
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "invoice_document", get_purchase_receipt_file_name(row.invoice_pdf));
		if (!row.invoice_pdf || row.invoice_pdf.split("?")[0].toLowerCase().endsWith(".pdf")) return;

		frappe.model.set_value(cdt, cdn, "invoice_pdf", null);
		frappe.msgprint({
			title: __("Unsupported File Format"),
			message: __("The purchase receipt must be a PDF file."),
			indicator: "red",
		});
	},
});

function configure_purchase_receipts_grid(frm) {
	const field = frm.get_field("custom_purchase_receipts");
	if (!field || !field.grid) return;
	field.grid.update_docfield_property("invoice_pdf", "options", {
		restrictions: { allowed_file_types: [".pdf"] },
		allow_web_link: false,
	});
	field.grid.update_docfield_property("supplier", "hidden", 1);
	field.grid.update_docfield_property("supplier", "in_list_view", 0);
	field.grid.set_column_disp("supplier", false);
	field.grid.wrapper.find(".grid-heading-row .row-index span").text("\u2116");
}

function get_purchase_receipt_file_name(fileUrl) {
	if (!fileUrl) return null;
	const path = fileUrl.split("?")[0];
	return decodeURIComponent(path.substring(path.lastIndexOf("/") + 1));
}

function restrict_duplicate_consolidated_order(frm) {
	if (frm.doc.docstatus !== 1 || frm.doc.material_request_type !== "Purchase") return;
	frappe.call({
		method: "erpnext.buying.procurement_order_reuse.get_material_request_coverage",
		args: { source_name: frm.doc.name },
	}).then((response) => {
		frm.remove_custom_button(__("Purchase Order"), __("Create"));
		if (!response.message?.has_remaining) return;
		const label = response.message.has_existing ? __("Create another consolidated purchase order") : __("Consolidated Purchase Order");
		frm.add_custom_button(label, () => frappe.model.open_mapped_doc({
			method: "erpnext.buying.procurement_automation.make_purchase_order",
			frm,
		}), __("Create"));
	});
}


function render_consolidated_purchase_orders(frm) {
	const field = frm.get_field("custom_consolidated_purchase_orders_html");
	if (!field) return;
	if (frm.is_new() || frm.doc.material_request_type !== "Purchase") {
		frm.set_df_property("custom_consolidated_purchase_orders_section", "hidden", 1);
		frm.set_df_property("custom_consolidated_purchase_orders_html", "hidden", 1);
		return;
	}

	frappe
		.call({
			method: "erpnext.buying.procurement_automation.get_material_request_consolidated_orders",
			args: { source_name: frm.doc.name },
		})
		.then((response) => {
			const rows = response.message || [];
			frm.set_df_property("custom_consolidated_purchase_orders_section", "hidden", rows.length ? 0 : 1);
			frm.set_df_property("custom_consolidated_purchase_orders_html", "hidden", rows.length ? 0 : 1);
			if (!rows.length) {
				field.$wrapper.empty();
				return;
			}
			const body = rows
				.map((row) => {
					const approval_status = row.docstatus === 2 ? __("Cancelled") : row.workflow_state || __("Draft");
					const procurement_status = row.procurement_completion_status || __("Not specified");
					return `<tr>
						<td><a href="/app/consolidated-purchase-order/${encodeURIComponent(row.name)}">${frappe.utils.escape_html(row.name)}</a></td>
						<td>${frappe.utils.escape_html(approval_status)}</td>
						<td>${frappe.utils.escape_html(procurement_status)}</td>
					</tr>`;
				})
				.join("");
			field.$wrapper.html(`<div class="table-responsive"><table class="table table-bordered table-sm" style="width:100%">
				<thead><tr><th>Зведене замовлення на придбання</th><th>Стан погодження</th><th>Стан закупівлі</th></tr></thead><tbody>${body}</tbody>
			</table></div>`);
		});
}
""".strip()


def after_migrate():
	sync_procurement_custom_fields()
	from erpnext.buying.procurement_document_details import backfill_order_details
	from erpnext.patches.setup_custom_fields import (
		setup_invoice_payment_routes,
		setup_procurement_document_details,
	)

	setup_procurement_document_details()
	if any(
		not frappe.get_meta(doctype).has_field("custom_payment_route_snapshot")
		for doctype in ("Purchase Invoice", "Payment Request")
	):
		setup_invoice_payment_routes()
	from erpnext.buying.order_justification import setup as setup_order_justification

	setup_order_justification()

	from erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order import (
		sync_all_consolidated_purchase_order_progress,
	)
	from erpnext.buying.procurement_automation import (
		sync_all_current_assignee_names,
		sync_all_procurement_participants,
		sync_existing_purchase_invoice_external_payment_details,
	)
	from erpnext.buying.procurement_final_approval import (
		migrate_final_approver_settings,
		sync_existing_approval_thresholds,
		sync_existing_final_approval_documents,
	)
	from erpnext.buying.procurement_workflow import sync_procurement_workflow

	sync_procurement_workflow()
	_sync_consolidated_procurement_users()
	backfill_order_details()
	# Refresh assignment display data without replaying live assignment rules for old documents.
	sync_all_current_assignee_names()
	sync_existing_approval_thresholds()
	sync_existing_final_approval_documents()
	migrate_final_approver_settings()
	sync_existing_purchase_invoice_external_payment_details()
	sync_all_consolidated_purchase_order_progress()
	sync_all_procurement_participants()
	_sync_client_scripts()
	_sync_list_fields()
	_sync_consolidated_material_requests()
	frappe.clear_cache(doctype="Material Request")
	frappe.clear_cache(doctype="Buying Settings")
	frappe.clear_cache(doctype="Purchase Order")
	frappe.clear_cache(doctype="Purchase Order Item")
	frappe.clear_cache(doctype="Purchase Receipt")
	frappe.clear_cache(doctype="Purchase Invoice")
	frappe.clear_cache(doctype="Payment Entry")
	frappe.clear_cache(doctype="Consolidated Purchase Order")
	frappe.clear_cache(doctype="Workspace")


def sync_procurement_custom_fields():
	_remove_legacy_purchase_invoice_supplier_files_section()
	from erpnext.patches.setup_custom_fields import PROCUREMENT_REVIEW_FIELDS

	create_custom_fields(CUSTOM_FIELDS, update=True)
	create_custom_fields(PROCUREMENT_REVIEW_FIELDS, update=True)
	_remove_purchase_receipt_ttn_fields()
	sync_purchase_receipt_parcel_fields()


def sync_purchase_receipt_parcel_fields():
	from erpnext.buying.doctype.consolidated_purchase_order.delivery import DELIVERY_METHODS

	parcel_enabled = "eval:doc.custom_is_parcel"
	fields = [
		{
			"fieldname": "custom_is_parcel",
			"fieldtype": "Check",
			"label": "This is a parcel",
			"insert_after": "is_return",
			"no_copy": 1,
		},
		{
			"fieldname": "custom_parcel_section",
			"fieldtype": "Section Break",
			"label": "Parcel Details",
			"insert_after": "return_against",
			"depends_on": parcel_enabled,
		},
		{
			"fieldname": "custom_parcel_carrier",
			"fieldtype": "Select",
			"label": "Postal Carrier",
			"options": "\n" + "\n".join(carrier for carrier, method in DELIVERY_METHODS.items() if method),
			"insert_after": "custom_parcel_section",
			"depends_on": parcel_enabled,
			"mandatory_depends_on": parcel_enabled,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_parcel_tracking_number",
			"fieldtype": "Data",
			"label": "Delivery Waybill Number",
			"insert_after": "custom_parcel_carrier",
			"depends_on": parcel_enabled,
			"mandatory_depends_on": parcel_enabled,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_parcel_recipient_column",
			"fieldtype": "Column Break",
			"insert_after": "custom_parcel_tracking_number",
			"depends_on": parcel_enabled,
		},
		{
			"fieldname": "custom_parcel_recipient_phone",
			"fieldtype": "Data",
			"label": "Recipient Phone",
			"options": "Phone",
			"insert_after": "custom_parcel_recipient_column",
			"depends_on": parcel_enabled,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_parcel_recipient_name",
			"fieldtype": "Data",
			"label": "Recipient Name",
			"insert_after": "custom_parcel_recipient_phone",
			"depends_on": parcel_enabled,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_parcel_matches_section",
			"fieldtype": "Section Break",
			"label": "Matching Purchase Orders",
			"insert_after": "custom_parcel_recipient_name",
			"depends_on": "",
			"collapsible": 1,
		},
		{
			"fieldname": "custom_parcel_matches_html",
			"fieldtype": "HTML",
			"insert_after": "custom_parcel_matches_section",
		},
	]
	create_custom_fields({"Purchase Receipt": fields}, update=True)


def _remove_legacy_purchase_invoice_supplier_files_section():
	"""Remove the separate top-level section replaced by the standard invoice section."""
	name = frappe.db.exists(
		"Custom Field",
		{"dt": "Purchase Invoice", "fieldname": "custom_supplier_invoice_files_section"},
	)
	if name:
		frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)


def _remove_purchase_receipt_ttn_fields():
	"""Drop the procurement TTN customization from Purchase Receipt."""
	for fieldname in PURCHASE_RECEIPT_TTN_FIELDS:
		name = frappe.db.exists("Custom Field", {"dt": "Purchase Receipt", "fieldname": fieldname})
		if name:
			frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
	frappe.clear_cache(doctype="Purchase Receipt")


def _sync_consolidated_material_requests():
	if not frappe.db.table_exists("Consolidated Purchase Order"):
		return

	parents = frappe.get_all("Consolidated Purchase Order", pluck="name")
	for parent in parents:
		material_requests = frappe.get_all(
			"Consolidated Purchase Order Item",
			filters={"parent": parent, "material_request": ["is", "set"]},
			pluck="material_request",
			distinct=True,
		)
		material_request = material_requests[0] if len(material_requests) == 1 else None
		frappe.db.set_value(
			"Consolidated Purchase Order",
			parent,
			"material_request",
			material_request,
			update_modified=False,
		)


def _sync_consolidated_procurement_users():
	"""Backfill the lead buyer and request initiator without storing display names twice."""
	if not frappe.db.table_exists("Consolidated Purchase Order"):
		return

	orders = frappe.get_all(
		"Consolidated Purchase Order",
		fields=["name", "owner", "initiator_user", "request_initiator_user", "docstatus", "workflow_state"],
	)
	for order in orders:
		lead_buyer = order.initiator_user or order.owner
		request_initiator = order.request_initiator_user
		material_requests = frappe.get_all(
			"Consolidated Purchase Order Item",
			filters={"parent": order.name, "material_request": ["is", "set"]},
			fields=["material_request"],
			distinct=True,
		)
		if material_requests:
			requests = frappe.get_all(
				"Material Request",
				filters={
					"name": ["in", [row.material_request for row in material_requests]],
				},
				fields=["owner", "custom_procurement_initiator_user"],
				order_by="creation asc",
			)
			if requests:
				request_initiator = requests[0].custom_procurement_initiator_user or requests[0].owner
		# A repeated draft deliberately has no initiator until the buyer selects one.
		if order.docstatus != 0 or order.workflow_state not in {None, "Чернетка", "Потребує доопрацювання"}:
			request_initiator = request_initiator or order.owner
		frappe.db.set_value(
			"Consolidated Purchase Order",
			order.name,
			{
				"initiator_user": lead_buyer,
				"request_initiator_user": request_initiator,
			},
			update_modified=False,
		)


def _sync_client_scripts():
	if frappe.db.exists("Client Script", LEGACY_CLIENT_SCRIPT_NAME):
		legacy_script = frappe.get_doc("Client Script", LEGACY_CLIENT_SCRIPT_NAME)
		if legacy_script.enabled:
			legacy_script.enabled = 0
			_save(legacy_script)

	_ensure_client_script(CLIENT_SCRIPT_NAME, "Consolidated Purchase Order", CLIENT_SCRIPT)
	_ensure_client_script(
		MATERIAL_REQUEST_CLIENT_SCRIPT_NAME,
		"Material Request",
		MATERIAL_REQUEST_CLIENT_SCRIPT,
	)


def _ensure_client_script(name, doctype, script):
	if frappe.db.exists("Client Script", name):
		doc = frappe.get_doc("Client Script", name)
	else:
		doc = frappe.new_doc("Client Script")
		doc.name = name
	doc.dt = doctype
	doc.view = "Form"
	doc.enabled = 1
	doc.script = script
	_save(doc)


def _sync_list_fields():
	_ensure_property_setter("workflow_state", "label", "Approval Stage", "Data")
	_ensure_property_setter("workflow_state", "in_list_view", "1", "Check")
	_ensure_property_setter("company", "in_list_view", "0", "Check")
	_ensure_property_setter("request_initiator_user", "in_list_view", "1", "Check")
	_ensure_property_setter("request_initiator_user", "label", "Initiator", "Data")
	_ensure_property_setter("procurement_completion_status", "label", "Status", "Data")
	_ensure_property_setter("procurement_completion_status", "in_list_view", "1", "Check")
	_sync_consolidated_purchase_order_list_view()


def _sync_consolidated_purchase_order_list_view():
	fields = [
		{"fieldname": "name", "label": "ID"},
		{"fieldname": "workflow_state", "label": "Approval Stage"},
		{"fieldname": "request_initiator_user", "label": "Initiator"},
		{"fieldname": "procurement_completion_status", "label": "Status"},
		{"fieldname": "transaction_date", "label": "Date"},
		{"fieldname": "payment_receipts_progress", "label": "Payment"},
		{"fieldname": "custom_has_delivery_note", "label": "Procurement Delivery Note"},
		{"fieldname": "grand_total", "label": "Grand Total"},
	]

	if frappe.db.exists("List View Settings", "Consolidated Purchase Order"):
		doc = frappe.get_doc("List View Settings", "Consolidated Purchase Order")
	else:
		doc = frappe.new_doc("List View Settings")
		doc.name = "Consolidated Purchase Order"

	doc.fields = json.dumps(fields)
	doc.total_fields = "9"
	_save(doc)


def _ensure_property_setter(fieldname, property_name, value, property_type):
	filters = {
		"doc_type": "Consolidated Purchase Order",
		"field_name": fieldname,
		"property": property_name,
	}
	name = frappe.db.exists("Property Setter", filters)
	if name:
		doc = frappe.get_doc("Property Setter", name)
		doc.value = value
		doc.property_type = property_type
		doc.is_system_generated = 1
		_save(doc)
		return
	make_property_setter("Consolidated Purchase Order", fieldname, property_name, value, property_type)


def _save(doc):
	if doc.is_new():
		doc.insert(ignore_permissions=True)
	else:
		# Compare against storage before invoking hooks on existing configuration.
		stored = frappe.get_doc(doc.doctype, doc.name)
		if doc.as_dict() != stored.as_dict():
			doc.save(ignore_permissions=True)
