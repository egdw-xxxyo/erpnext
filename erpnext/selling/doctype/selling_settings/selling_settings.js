// Copyright (c) 2016, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on("Selling Settings", {
	refresh(frm) {
		if (!frm.naming_controller) frm.naming_controller = new frappe.ui.NamingSeriesController(frm);

		const display = frm.doc.cust_master_name === "Naming Series";
		frm.set_df_property("naming_series_details", "hidden", !display);
		frm.set_df_property("configure", "hidden", !display);

		if (display) {
			frm.naming_controller.load_master_series("Customer", "naming_series_details");
		}

		frm.naming_controller.render_table("transaction_naming_html", get_transactions(frm));
		render_update_groups(frm);
	},

	cust_master_name(frm) {
		const display = frm.doc.cust_master_name === "Naming Series";
		frm.set_df_property("naming_series_details", "hidden", !display);
		frm.set_df_property("configure", "hidden", !display);

		if (display) {
			frm.naming_controller.load_master_series("Customer", "naming_series_details");
		} else {
			frm.doc.naming_series_details = "";
			frm.refresh_field("naming_series_details");
		}

		frm.naming_controller.render_table("transaction_naming_html", get_transactions(frm));
	},

	configure(frm) {
		frm.naming_controller.show_naming_series_dialog("Customer", ({ naming_series_options }) => {
			frm.doc.naming_series_details = naming_series_options;
			frm.refresh_field("naming_series_details");
		});
	},

	after_save(frm) {
		frappe.boot.user.defaults.editable_price_list_rate = frm.doc.editable_price_list_rate;
	},
});

const sales_order_update_group = "Sales Order Update Group";

async function edit_update_group(frm, group) {
	const saved = group
		? await frappe.xcall("frappe.client.get", { doctype: sales_order_update_group, name: group.name })
		: null;
	const title = group ? __("Edit Update Group") : __("Add Update Group");
	const dialog = new frappe.ui.Dialog({
		title,
		fields: [
			{ fieldtype: "Data", fieldname: "group_name", label: __("Group Name"), reqd: 1 },
			{
				fieldtype: "MultiSelectList",
				fieldname: "members",
				label: __("Members"),
				reqd: 1,
				get_data: async (text) => {
					const users = await frappe.db.get_link_options("User", text, {
						enabled: 1,
						user_type: "System User",
						name: ["!=", "Guest"],
					});
					return users.map(({ value, label, description }) => ({
						value,
						label: frappe.utils.escape_html(label || value),
						description: frappe.utils.escape_html(description || ""),
					}));
				},
			},
			{
				fieldtype: "Check",
				fieldname: "select_by_default",
				label: __("Select for New Sales Orders"),
			},
		],
		primary_action_label: __("Save"),
		primary_action: async (values) => {
			dialog.disable_primary_action();
			try {
				const old_members = new Map((saved?.members || []).map((row) => [row.user, row]));
				const members = values.members.map((user) => old_members.get(user) || { user });
				const doc = { ...saved, ...values, members, doctype: sales_order_update_group };
				await frappe.xcall(saved ? "frappe.client.save" : "frappe.client.insert", { doc });
				dialog.hide();
				await render_update_groups(frm);
			} finally {
				dialog.enable_primary_action();
			}
		},
	});
	dialog.$wrapper.addClass("sales-order-group-dialog");
	dialog.fields_dict.members.$list_wrapper.find('[data-toggle="dropdown"]').attr("data-display", "static");
	if (saved) {
		await dialog.set_values({
			group_name: saved.group_name,
			members: saved.members.map((row) => row.user),
			select_by_default: saved.select_by_default,
		});
	}
	erpnext.utils.show_single_use_dialog(dialog);
}

async function render_update_groups(frm) {
	const field = frm.get_field("sales_order_update_groups");
	if (!field) return;
	const root = $('<div class="sales-order-group-manager">').appendTo(field.$wrapper.empty());
	if (frappe.model.can_create(sales_order_update_group)) {
		$('<button type="button" class="btn btn-sm btn-default sales-order-group-action">')
			.append(frappe.utils.icon("plus", "sm"), document.createTextNode(__("Add Update Group")))
			.on("click", () => edit_update_group(frm))
			.appendTo(root);
	}
	const list = $('<div class="sales-order-group-list">').text(__("Loading...")).appendTo(root);
	try {
		const groups = await frappe.xcall(
			"erpnext.selling.doctype.sales_order.recipient_groups.get_settings_groups",
			{},
			"GET"
		);
		if (!root[0].isConnected) return;
		list.empty();
		if (!groups.length) $('<p class="text-muted m-0">').text(__("No update groups yet")).appendTo(list);
		for (const group of groups) {
			const card = $('<article class="sales-order-group-card">').appendTo(list);
			const heading = $("<div>").appendTo(card);
			$("<strong>").text(group.group_name).appendTo(heading);
			if (group.select_by_default) {
				$('<span class="indicator-pill blue no-indicator-dot">')
					.text(__("Selected by Default"))
					.appendTo(heading);
			}
			$("<p>").text(group.member_names.join(", ")).appendTo(heading);
			if (frappe.model.can_write(sales_order_update_group)) {
				$('<button type="button" class="btn btn-sm btn-default sales-order-group-action">')
					.append(frappe.utils.icon("edit", "sm"), document.createTextNode(__("Edit")))
					.on("click", () => edit_update_group(frm, group))
					.appendTo(card);
			}
		}
	} catch {
		list.text(__("Could not load update groups"));
	}
}

function get_transactions(frm) {
	const transactions = [
		{ label: __("Customer"), doctype: "Customer" },
		{ label: __("Quotation"), doctype: "Quotation" },
		{ label: __("Sales Order"), doctype: "Sales Order" },
		{ label: __("Sales Invoice"), doctype: "Sales Invoice" },
		{ label: __("Delivery Note"), doctype: "Delivery Note" },
	];

	if (frm.doc.cust_master_name !== "Naming Series") {
		return transactions.filter((t) => t.doctype !== "Customer");
	}

	return transactions;
}
