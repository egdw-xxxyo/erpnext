// Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
// License: GNU General Public License v3. See license.txt

cur_frm.cscript.tax_table = "Sales Taxes and Charges";

erpnext.accounts.taxes.setup_tax_filters("Sales Taxes and Charges");
erpnext.accounts.taxes.setup_tax_validations("Sales Order");
erpnext.sales_common.setup_selling_controller();

frappe.ui.form.on("Sales Order", {
	setup: function (frm) {
		frappe.model.with_doctype("BpAK Planned Item");
		frm.custom_make_buttons = {
			"Delivery Note": "Delivery Note",
			"Pick List": "Pick List",
			"Sales Invoice": "Sales Invoice",
			"Material Request": "Material Request",
			"Purchase Order": "Purchase Order",
			Project: "Project",
			"Payment Entry": "Payment",
			"Work Order": "Work Order",
			"Production Plan": "Production Plan",
		};
		frm.add_fetch("customer", "tax_id", "tax_id");

		// formatter for material request item
		frm.set_indicator_formatter("item_code", function (doc) {
			let color;
			if (!doc.qty && frm.doc.has_unit_price_items) {
				color = "yellow";
			} else if (doc.stock_qty - doc.delivered_qty <= doc.actual_qty) {
				color = "green";
			} else {
				color = "orange";
			}

			return color;
		});

		frm.set_query("bom_no", "items", function (doc, cdt, cdn) {
			var row = locals[cdt][cdn];
			return {
				filters: {
					item: row.item_code,
				},
			};
		});

		frm.set_query("sales_person", "sales_team", function () {
			return {
				filters: {
					is_group: 0,
					enabled: 1,
				},
			};
		});

		frm.set_df_property("packed_items", "cannot_add_rows", true);
		frm.set_df_property("packed_items", "cannot_delete_rows", true);
	},
	delivery_date(frm) {
		if (frm.doc.delivery_date) {
			frm.doc.items.forEach((d) => {
				frappe.model.set_value(d.doctype, d.name, "delivery_date", frm.doc.delivery_date);
			});
		}
	},
	transaction_date(frm) {
		prevent_past_delivery_dates(frm);
		frm.set_value("delivery_date", "");
		frm.doc.items.forEach((d) => {
			frappe.model.set_value(d.doctype, d.name, "delivery_date", "");
		});
	},

	delivered_in_bpaks: function (frm) {
		erpnext.selling.add_bpak_buttons(frm);
		erpnext.selling.setup_bpak_create_button(frm);
	},

	refresh: function (frm) {
		frm.fields_dict["items"].grid.update_docfield_property(
			"add_schedule",
			"hidden",
			frm.is_new() || frm.doc.docstatus === 1 ? true : false
		);

		setup_sales_order_barcode(frm);
		setup_sales_order_print_labels(frm);
		erpnext.selling.add_bpak_buttons(frm);
		erpnext.selling.setup_bpak_create_button(frm);
		erpnext.selling.render_bpak_progress(frm);
		erpnext.selling.setup_attachment_buttons(frm);
		erpnext.selling.render_attachment_tree(frm);
		erpnext.selling.render_attachment_progress(frm);
		if (frm.doc.docstatus === 1) {
			if (
				frm.doc.status !== "Closed" &&
				(frm.doc.production_route_stage ||
					(flt(frm.doc.per_delivered) < 100 && flt(frm.doc.per_billed) < 100)) &&
				frm.doc.production_route_stage !== "Operational Review Rejected" &&
				frm.has_perm("write") &&
				!frm.doc.is_subcontracted
			) {
				frm.add_custom_button(__("Update Items"), () => {
					erpnext.utils.update_child_items({
						frm,
						child_docname: "items",
						cannot_add_row: false,
						has_reserved_stock: frm.doc.__onload?.has_reserved_stock,
						on_dialog: frm.has_perm("create")
							? (dialog, add_item) =>
									erpnext.selling.add_update_item_picker(frm, dialog, add_item)
							: undefined,
					});
				});
			}
			if (
				frm.doc.status !== "Closed" &&
				flt(frm.doc.per_delivered) < 100 &&
				flt(frm.doc.per_billed) < 100 &&
				frm.has_perm("write") &&
				!frm.doc.is_subcontracted
			) {
				// Stock Reservation > Reserve button should only be visible if the SO has unreserved stock and no Pick List is created against the SO.
				if (
					frm.doc.__onload &&
					frm.doc.__onload.has_unreserved_stock &&
					flt(frm.doc.per_picked) === 0
				) {
					frm.add_custom_button(
						__("Reserve"),
						() => frm.events.create_stock_reservation_entries(frm),
						__("Stock Reservation")
					);
				}
			}

			// Stock Reservation > Unreserve button will be only visible if the SO has un-delivered reserved stock.
			if (
				frm.doc.__onload &&
				frm.doc.__onload.has_reserved_stock &&
				frappe.model.can_cancel("Stock Reservation Entry") &&
				!frm.doc.is_subcontracted
			) {
				frm.add_custom_button(
					__("Unreserve"),
					() => frm.events.cancel_stock_reservation_entries(frm),
					__("Stock Reservation")
				);
			}

			if (!frm.doc.is_subcontracted) {
				frm.doc.items.forEach((item) => {
					if (
						flt(item.stock_reserved_qty) > 0 &&
						frappe.model.can_read("Stock Reservation Entry")
					) {
						frm.add_custom_button(
							__("Reserved Stock"),
							() => frm.events.show_reserved_stock(frm),
							__("Stock Reservation")
						);
						return;
					}
				});
			}
		}

		if (frm.doc.docstatus === 0) {
			erpnext.set_unit_price_items_note(frm);

			if (frm.doc.is_internal_customer) {
				frm.events.get_items_from_internal_purchase_order(frm);
			}

			if (frm.doc.docstatus === 0 && !frm.doc.is_subcontracted) {
				frappe.call({
					method: "erpnext.selling.doctype.sales_order.sales_order.get_stock_reservation_status",
					callback: function (r) {
						if (!r.message) {
							frm.set_value("reserve_stock", 0);
							frm.set_df_property("reserve_stock", "read_only", 1);
							frm.set_df_property("reserve_stock", "hidden", 1);
							frm.fields_dict.items.grid.update_docfield_property("reserve_stock", "hidden", 1);
							frm.fields_dict.items.grid.update_docfield_property(
								"reserve_stock",
								"default",
								0
							);
							frm.fields_dict.items.grid.update_docfield_property(
								"reserve_stock",
								"read_only",
								1
							);
						}
					},
				});
			}
		}
		prevent_past_delivery_dates(frm);
		// Hide `Reserve Stock` field description in submitted or cancelled Sales Order.
		if (frm.doc.docstatus > 0) {
			frm.set_df_property("reserve_stock", "description", null);
		}
	},

	get_items_from_internal_purchase_order(frm) {
		if (!frappe.model.can_read("Purchase Order")) {
			return;
		}

		frm.add_custom_button(
			__("Purchase Order"),
			() => {
				erpnext.utils.map_current_doc({
					method: "erpnext.buying.doctype.purchase_order.purchase_order.make_inter_company_sales_order",
					source_doctype: "Purchase Order",
					target: frm,
					setters: [
						{
							label: __("Supplier"),
							fieldname: "supplier",
							fieldtype: "Link",
							options: "Supplier",
						},
					],
					get_query_filters: {
						company: frm.doc.company,
						is_internal_supplier: 1,
						docstatus: 1,
						status: ["!=", "Completed"],
					},
				});
			},
			__("Get Items From")
		);
	},

	customer: function (frm) {
		erpnext.utils.set_military_unit_from_party(frm, "Customer", frm.doc.customer);
	},

	onload: function (frm) {
		if (!frm.doc.transaction_date) {
			frm.set_value("transaction_date", frappe.datetime.get_today());
		}
		erpnext.queries.setup_queries(frm, "Warehouse", function () {
			return {
				filters: [
					["Warehouse", "company", "in", ["", cstr(frm.doc.company)]],
					["Warehouse", "is_group", "=", 0],
				],
			};
		});

		frm.set_query("warehouse", "items", function (doc, cdt, cdn) {
			let row = locals[cdt][cdn];
			let query = {
				filters: [
					["Warehouse", "company", "in", ["", cstr(frm.doc.company)]],
					["Warehouse", "is_group", "=", 0],
				],
			};
			if (row.item_code) {
				query.query = "erpnext.controllers.queries.warehouse_query";
				query.filters.push(["Bin", "item_code", "=", row.item_code]);
			}
			return query;
		});

		// On cancel and amending a sales order with advance payment, reset advance paid amount
		if (frm.is_new()) {
			frm.set_value("advance_paid", 0);
		}

		frm.ignore_doctypes_on_cancel_all = [
			"Purchase Order",
			"Unreconcile Payment",
			"Unreconcile Payment Entries",
			"Delivery Schedule Item",
		];
	},

	create_stock_reservation_entries(frm) {
		const dialog = new frappe.ui.Dialog({
			title: __("Stock Reservation"),
			size: "extra-large",
			fields: [
				{
					fieldname: "set_warehouse",
					fieldtype: "Link",
					label: __("Set Warehouse"),
					options: "Warehouse",
					default: frm.doc.set_warehouse,
					get_query: () => {
						return {
							filters: [["Warehouse", "is_group", "!=", 1]],
						};
					},
					onchange: () => {
						if (dialog.get_value("set_warehouse")) {
							dialog.fields_dict.items.df.data.forEach((row) => {
								row.warehouse = dialog.get_value("set_warehouse");
							});
							dialog.fields_dict.items.grid.refresh();
						}
					},
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "add_item",
					fieldtype: "Link",
					label: __("Add Item"),
					options: "Sales Order Item",
					get_query: () => {
						return {
							query: "erpnext.controllers.queries.get_filtered_child_rows",
							filters: {
								parenttype: frm.doc.doctype,
								parent: frm.doc.name,
								reserve_stock: 1,
							},
						};
					},
					onchange: () => {
						let sales_order_item = dialog.get_value("add_item");

						if (sales_order_item) {
							frm.doc.items.forEach((item) => {
								if (item.name === sales_order_item) {
									let unreserved_qty =
										(flt(item.stock_qty) -
											(item.stock_reserved_qty
												? flt(item.stock_reserved_qty)
												: flt(item.delivered_qty) * flt(item.conversion_factor))) /
										flt(item.conversion_factor);

									if (unreserved_qty > 0) {
										dialog.fields_dict.items.df.data.forEach((row) => {
											if (row.sales_order_item === sales_order_item) {
												unreserved_qty -= row.qty_to_reserve;
											}
										});
									}

									dialog.fields_dict.items.df.data.push({
										sales_order_item: item.name,
										item_code: item.item_code,
										warehouse: dialog.get_value("set_warehouse") || item.warehouse,
										qty_to_reserve: Math.max(unreserved_qty, 0),
									});
									dialog.fields_dict.items.grid.refresh();
									dialog.set_value("add_item", undefined);
								}
							});
						}
					},
				},
				{ fieldtype: "Section Break" },
				{
					fieldname: "items",
					fieldtype: "Table",
					label: __("Items to Reserve"),
					allow_bulk_edit: false,
					cannot_add_rows: true,
					cannot_delete_rows: true,
					data: [],
					fields: [
						{
							fieldname: "sales_order_item",
							fieldtype: "Link",
							label: __("Sales Order Item"),
							options: "Sales Order Item",
							reqd: 1,
							in_list_view: 1,
							get_query: () => {
								return {
									query: "erpnext.controllers.queries.get_filtered_child_rows",
									filters: {
										parenttype: frm.doc.doctype,
										parent: frm.doc.name,
										reserve_stock: 1,
									},
								};
							},
							onchange: (event) => {
								if (event) {
									let name = $(event.currentTarget).closest(".grid-row").attr("data-name");
									let item_row =
										dialog.fields_dict.items.grid.grid_rows_by_docname[name].doc;

									frm.doc.items.forEach((item) => {
										if (item.name === item_row.sales_order_item) {
											item_row.item_code = item.item_code;
										}
									});
									dialog.fields_dict.items.grid.refresh();
								}
							},
						},
						{
							fieldname: "item_code",
							fieldtype: "Link",
							label: __("Item Code"),
							options: "Item",
							reqd: 1,
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldname: "warehouse",
							fieldtype: "Link",
							label: __("Warehouse"),
							options: "Warehouse",
							reqd: 1,
							in_list_view: 1,
							get_query: () => {
								return {
									filters: [["Warehouse", "is_group", "!=", 1]],
								};
							},
						},
						{
							fieldname: "qty_to_reserve",
							fieldtype: "Float",
							label: __("Qty"),
							reqd: 1,
							in_list_view: 1,
						},
					],
				},
			],
			primary_action_label: __("Reserve Stock"),
			primary_action: () => {
				var data = { items: dialog.fields_dict.items.grid.get_selected_children() };

				if (data.items && data.items.length > 0) {
					frappe.call({
						doc: frm.doc,
						method: "create_stock_reservation_entries",
						args: {
							items_details: data.items,
							notify: true,
						},
						freeze: true,
						freeze_message: __("Reserving Stock..."),
						callback: (r) => {
							frm.doc.__onload.has_unreserved_stock = false;
							frm.reload_doc();
						},
					});

					dialog.hide();
				} else {
					frappe.msgprint(__("Please select items to reserve."));
				}
			},
		});

		frm.doc.items.forEach((item) => {
			if (item.reserve_stock) {
				let unreserved_qty =
					(flt(item.stock_qty) -
						(item.stock_reserved_qty
							? flt(item.stock_reserved_qty)
							: flt(item.delivered_qty) * flt(item.conversion_factor))) /
					flt(item.conversion_factor);

				if (unreserved_qty > 0) {
					dialog.fields_dict.items.df.data.push({
						__checked: 1,
						sales_order_item: item.name,
						item_code: item.item_code,
						warehouse: item.warehouse,
						qty_to_reserve: unreserved_qty,
					});
				}
			}
		});

		dialog.fields_dict.items.grid.refresh();
		dialog.show();
	},

	cancel_stock_reservation_entries(frm) {
		const dialog = new frappe.ui.Dialog({
			title: __("Stock Unreservation"),
			size: "extra-large",
			fields: [
				{
					fieldname: "sr_entries",
					fieldtype: "Table",
					label: __("Reserved Stock"),
					allow_bulk_edit: false,
					cannot_add_rows: true,
					cannot_delete_rows: true,
					in_place_edit: true,
					data: [],
					fields: [
						{
							fieldname: "sre",
							fieldtype: "Link",
							label: __("Stock Reservation Entry"),
							options: "Stock Reservation Entry",
							reqd: 1,
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldname: "item_code",
							fieldtype: "Link",
							label: __("Item Code"),
							options: "Item",
							reqd: 1,
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldname: "warehouse",
							fieldtype: "Link",
							label: __("Warehouse"),
							options: "Warehouse",
							reqd: 1,
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldname: "qty",
							fieldtype: "Float",
							label: __("Qty"),
							reqd: 1,
							read_only: 1,
							in_list_view: 1,
						},
					],
				},
			],
			primary_action_label: __("Unreserve Stock"),
			primary_action: () => {
				var data = { sr_entries: dialog.fields_dict.sr_entries.grid.get_selected_children() };

				if (data.sr_entries && data.sr_entries.length > 0) {
					frappe.call({
						doc: frm.doc,
						method: "cancel_stock_reservation_entries",
						args: {
							sre_list: data.sr_entries.map((item) => item.sre),
						},
						freeze: true,
						freeze_message: __("Unreserving Stock..."),
						callback: (r) => {
							frm.doc.__onload.has_reserved_stock = false;
							frm.reload_doc();
						},
					});

					dialog.hide();
				} else {
					frappe.msgprint(__("Please select items to unreserve."));
				}
			},
		});

		frappe
			.call({
				method: "erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry.get_stock_reservation_entries_for_voucher",
				args: {
					voucher_type: frm.doctype,
					voucher_no: frm.docname,
				},
				callback: (r) => {
					if (!r.exc && r.message) {
						r.message.forEach((sre) => {
							if (flt(sre.reserved_qty) > flt(sre.delivered_qty)) {
								dialog.fields_dict.sr_entries.df.data.push({
									sre: sre.name,
									item_code: sre.item_code,
									warehouse: sre.warehouse,
									qty: flt(sre.reserved_qty) - flt(sre.delivered_qty),
								});
							}
						});
					}
				},
			})
			.then((r) => {
				dialog.fields_dict.sr_entries.grid.refresh();
				dialog.show();
			});
	},

	show_reserved_stock(frm) {
		// Get the latest modified date from the items table.
		var to_date = moment(new Date(Math.max(...frm.doc.items.map((e) => new Date(e.modified))))).format(
			"YYYY-MM-DD"
		);

		frappe.route_options = {
			company: frm.doc.company,
			from_date: frm.doc.transaction_date,
			to_date: to_date,
			voucher_type: frm.doc.doctype,
			voucher_no: frm.doc.name,
		};
		frappe.set_route("query-report", "Reserved Stock");
	},

	prepare_delivery_schedule(frm, row, data) {
		let fields = [
			{
				fieldtype: "Date",
				fieldname: "delivery_date",
				label: __("First Delivery Date"),
				reqd: 1,
				default: row.delivery_date || frm.doc.delivery_date || frappe.datetime.get_today(),
			},
			{
				fieldtype: "Float",
				fieldname: "qty",
				label: __("Qty"),
				read_only: 1,
				default: row.qty || 0,
			},
			{
				fieldtype: "Column Break",
			},
			{
				fieldtype: "Select",
				fieldname: "frequency",
				label: __("Frequency"),
				options: "\nWeekly\nMonthly\nQuarterly\nHalf Yearly\nYearly",
			},
			{
				fieldtype: "Int",
				fieldname: "no_of_deliveries",
				label: __("No of Deliveries"),
			},
			{
				fieldtype: "Section Break",
			},
			{
				fieldtype: "Button",
				fieldname: "get_delivery_schedule",
				label: __("Get Delivery Schedule"),
				click: () => {
					frappe.db.get_value("UOM", row.uom, "must_be_whole_number", (r) => {
						frm.events.add_delivery_schedule(frm, row, r.must_be_whole_number);
					});
				},
			},
			{
				fieldtype: "Table",
				data: [],
				fieldname: "delivery_schedule",
				label: __("Delivery Schedule"),
				fields: [
					{
						fieldtype: "Date",
						fieldname: "delivery_date",
						label: __("Delivery Date"),
						reqd: 1,
						in_list_view: 1,
					},
					{
						fieldtype: "Float",
						fieldname: "qty",
						label: __("Qty"),
						reqd: 1,
						in_list_view: 1,
					},
					{
						fieldtype: "Data",
						fieldname: "Name",
						label: __("name"),
						read_only: 1,
					},
				],
			},
		];

		frm.schedule_dialog = new frappe.ui.Dialog({
			title: __("Delivery Schedule"),
			fields: fields,
			size: "large",
			primary_action_label: __("Add Schedule"),
			primary_action: (data) => {
				if (!data.delivery_schedule || !data.delivery_schedule.length) {
					frappe.throw(__("Please enter at least one delivery date and quantity"));
				}

				let total_qty = 0;
				data.delivery_schedule.forEach((d) => {
					if (!d.qty) {
						frappe.throw(__("Please enter a valid quantity"));
					}
					total_qty += flt(d.qty);
				});

				if (total_qty > flt(row.qty)) {
					frappe.throw(
						__("Total quantity in delivery schedule cannot be greater than the item quantity")
					);
				}

				frappe.call({
					doc: frm.doc,
					method: "create_delivery_schedule",
					args: {
						child_row: row,
						schedules: data.delivery_schedule,
					},
					freeze: true,
					freeze_message: __("Creating Delivery Schedule..."),
					callback: function () {
						frm.refresh_field("items");
						frm.schedule_dialog.hide();
					},
				});
			},
		});

		frm.schedule_dialog.show();

		if (data?.length) {
			data.forEach((d) => {
				if (d.delivery_date && d.qty) {
					frm.schedule_dialog.fields_dict.delivery_schedule.df.data.push({
						delivery_date: d.delivery_date,
						qty: d.qty,
						name: d.name,
					});
				}
			});

			frm.schedule_dialog.fields_dict.delivery_schedule.refresh();
		}
	},

	add_delivery_schedule(frm, row, must_be_whole_number) {
		let first_delivery_date = frm.schedule_dialog.get_value("delivery_date");
		let frequency = frm.schedule_dialog.get_value("frequency");
		let no_of_deliveries = cint(frm.schedule_dialog.get_value("no_of_deliveries"));

		if (!frequency) {
			frappe.throw(__("Please select a frequency for delivery schedule"));
		}
		if (!first_delivery_date) {
			frappe.throw(__("Please enter the first delivery date"));
		}
		if (no_of_deliveries <= 0) {
			frappe.throw(__("Please enter a valid number of deliveries"));
		}

		const month_mapper = {
			Monthly: 1,
			Quarterly: 3,
			"Half Yearly": 6,
			Yearly: 12,
		};

		frm.schedule_dialog.fields_dict.delivery_schedule.df.data = [];
		let qty_to_deliver = row.qty;
		let qty_per_delivery = qty_to_deliver / no_of_deliveries;

		for (let i = 0; i < no_of_deliveries; i++) {
			let qty;
			const is_last = i === no_of_deliveries - 1;

			if (is_last) {
				qty = qty_to_deliver;
			} else {
				qty = must_be_whole_number ? cint(qty_per_delivery) : qty_per_delivery;
				qty_to_deliver -= qty;
			}

			frm.schedule_dialog.fields_dict.delivery_schedule.df.data.push({
				delivery_date: first_delivery_date,
				qty: qty,
			});

			if (!is_last) {
				if (frequency === "Weekly") {
					first_delivery_date = frappe.datetime.add_days(first_delivery_date, 7);
				} else {
					first_delivery_date = frappe.datetime.add_months(
						first_delivery_date,
						month_mapper[frequency]
					);
				}
			}
		}

		frm.schedule_dialog.fields_dict.delivery_schedule.refresh();
	},

	set_delivery_schedule(frm, row, data) {
		data.forEach((d) => {
			if (d.delivery_date && d.qty) {
				frm.schedule_dialog.fields_dict.delivery_schedule.df.data.push({
					delivery_date: d.delivery_date,
					qty: d.qty,
				});
			}
		});

		frm.schedule_dialog.fields_dict.delivery_schedule.refresh();
	},

	get_subcontracting_boms_for_finished_goods: function (fg_item) {
		return frappe.call({
			method: "erpnext.subcontracting.doctype.subcontracting_bom.subcontracting_bom.get_subcontracting_boms_for_finished_goods",
			args: {
				fg_items: fg_item,
			},
		});
	},

	get_subcontracting_boms_for_service_item: function (service_item) {
		return frappe.call({
			method: "erpnext.subcontracting.doctype.subcontracting_bom.subcontracting_bom.get_subcontracting_boms_for_service_item",
			args: {
				service_item: service_item,
			},
		});
	},
});

frappe.ui.form.on("Sales Order Item", {
	item_code: async function (frm, cdt, cdn) {
		var row = locals[cdt][cdn];
		if (frm.doc.delivery_date) {
			row.delivery_date = frm.doc.delivery_date;
			refresh_field("delivery_date", cdn, "items");
		} else {
			frm.script_manager.copy_from_first_row("items", row, ["delivery_date"]);
		}

		if (frm.doc.is_subcontracted) {
			if (row.item_code && !row.fg_item) {
				var result = await frm.events.get_subcontracting_boms_for_service_item(row.item_code);

				if (result.message && Object.keys(result.message).length) {
					var finished_goods = Object.keys(result.message);

					// Set FG if only one active Subcontracting BOM is found
					if (finished_goods.length === 1) {
						row.fg_item = result.message[finished_goods[0]].finished_good;
						row.uom = result.message[finished_goods[0]].finished_good_uom;
						refresh_field("items");
					} else {
						const dialog = new frappe.ui.Dialog({
							title: __("Select Finished Good"),
							size: "small",
							fields: [
								{
									fieldname: "finished_good",
									fieldtype: "Autocomplete",
									label: __("Finished Good"),
									options: finished_goods,
								},
							],
							primary_action_label: __("Select"),
							primary_action: () => {
								var subcontracting_bom = result.message[dialog.get_value("finished_good")];

								if (subcontracting_bom) {
									row.fg_item = subcontracting_bom.finished_good;
									row.uom = subcontracting_bom.finished_good_uom;
									refresh_field("items");
								}

								dialog.hide();
							},
						});

						dialog.show();
					}
				}
			}
		}
	},

	delivery_date: function (frm, cdt, cdn) {
		if (!frm.doc.delivery_date) {
			erpnext.utils.copy_value_in_all_rows(frm.doc, cdt, cdn, "items", "delivery_date");
		}
	},

	add_schedule(frm, cdt, cdn) {
		let row = locals[cdt][cdn];

		if (row.__islocal) {
			frappe.throw(__("Please save the Sales Order before adding a delivery schedule."));
		}

		frappe.call({
			method: "get_delivery_schedule",
			doc: frm.doc,
			args: {
				sales_order_item: row.name,
			},
			callback: function (r) {
				frm.events.prepare_delivery_schedule(frm, row, r.message);
			},
		});
	},

	fg_item: async function (frm, cdt, cdn) {
		if (frm.doc.is_subcontracted) {
			var row = locals[cdt][cdn];

			if (row.fg_item) {
				var result = await frm.events.get_subcontracting_boms_for_finished_goods(row.fg_item);

				if (result.message && Object.keys(result.message).length) {
					frappe.model.set_value(cdt, cdn, "item_code", result.message.service_item);
					frappe.model.set_value(
						cdt,
						cdn,
						"qty",
						flt(row.fg_item_qty) * flt(result.message.conversion_factor)
					);
					frappe.model.set_value(cdt, cdn, "uom", result.message.service_item_uom);
				}
			}
		}
	},

	qty: async function (frm, cdt, cdn) {
		if (frm.doc.is_subcontracted) {
			var row = locals[cdt][cdn];

			if (row.fg_item) {
				var result = await frm.events.get_subcontracting_boms_for_finished_goods(row.fg_item);

				if (
					result.message &&
					row.item_code == result.message.service_item &&
					row.uom == result.message.service_item_uom
				) {
					frappe.model.set_value(
						cdt,
						cdn,
						"fg_item_qty",
						flt(row.qty) / flt(result.message.conversion_factor)
					);
				}
			}
		}
	},
});

erpnext.selling.SalesOrderController = class SalesOrderController extends erpnext.selling.SellingController {
	setup(doc) {
		this.setup_accounting_dimension_triggers();
		super.setup(doc);
	}
	onload(doc, dt, dn) {
		super.onload(doc, dt, dn);
	}

	refresh(doc, dt, dn) {
		var me = this;
		super.refresh();

		if (doc.docstatus == 1) {
			if (
				doc.is_subcontracted &&
				this.frm.has_perm("write") &&
				!["Closed", "Completed"].includes(doc.status) &&
				flt(doc.per_delivered) < 100 &&
				flt(doc.per_billed) < 100
			) {
				if (!doc.__onload || doc.__onload.can_update_items) {
					this.frm.add_custom_button(__("Update Items"), () => {
						erpnext.utils.update_child_items({
							frm: this.frm,
							child_docname: "items",
							child_doctype: "Sales Order Detail",
							cannot_add_row: false,
						});
					});
				}
			}
			this.add_creation_menu(doc);
		}
		this.add_order_actions(doc);

		if (
			this.frm.doc.docstatus === 0 &&
			frappe.model.can_read("Quotation") &&
			!this.frm.doc.is_subcontracted
		) {
			this.frm.add_custom_button(
				__("Quotation"),
				function () {
					let d = erpnext.utils.map_current_doc({
						method: "erpnext.selling.doctype.quotation.quotation.make_sales_order",
						source_doctype: "Quotation",
						target: me.frm,
						setters: [
							{
								label: __("Customer"),
								fieldname: "party_name",
								fieldtype: "Link",
								options: "Customer",
								default: me.frm.doc.customer || undefined,
							},
						],
						get_query_filters: {
							company: me.frm.doc.company,
							docstatus: 1,
							status: ["not in", ["Lost", "Ordered"]],
						},
						allow_child_item_selection: true,
						child_fieldname: "items",
						child_columns: ["item_code", "item_name", "qty", "rate", "amount"],
					});
				},
				__("Get Items From")
			);
		}

		this.order_type(doc);
	}

	add_order_actions(doc) {
		const { page } = this.frm;
		page.actions.find(".sales-order-action").closest("li").remove();
		if (!page.actions.find(".dropdown-item").length) page.hide_actions_menu();
		if (Number(doc.docstatus) !== 1 || this.frm.is_dirty()) return;

		const add = (label, run) => page.add_action_item(label, run, true).addClass("sales-order-action");
		for (const { label, run } of erpnext.sales_order_production_route.get_actions(this.frm)) {
			add(label, run);
		}
		if (!this.frm.has_perm("submit")) return;

		if (doc.status === "Closed") {
			add(__("Re-open", null, "Sales Order"), () => this.update_status("Re-open", "Draft"));
			return;
		}
		const pending = flt(doc.per_delivered) < 100 || flt(doc.per_billed) < 100;
		if (doc.status === "On Hold") {
			add(__("Resume", null, "Sales Order"), () => this.update_status("Resume", "Draft"));
		} else if (pending) {
			add(__("Hold", null, "Sales Order"), () => this.hold_sales_order());
		}
		if (pending) add(__("Close"), () => this.close_sales_order());
	}

	add_creation_menu(doc) {
		const group = __("Create");
		if (doc.production_route_stage && doc.production_route_stage !== "Ready for Packing and Invoicing") {
			this.frm.remove_custom_button(__("Quality Inspection(s)"), group);
			if (!doc.__onload?.production_route?.can_create) return;

			if (frappe.model.can_create("Work Order")) {
				this.frm.add_custom_button(__("Work Order"), () => this.make_work_order(), group);
			}
			if (frappe.model.can_create("Material Request")) {
				this.frm.add_custom_button(__("Material Request"), () => this.make_material_request(), group);
			}
		} else if (doc.status !== "Closed") {
			this.add_standard_creation_menu(doc);
		}
		if (this.frm.page.get_inner_group_button(group).length) {
			this.frm.page.set_inner_btn_group_as_primary(group);
		}
	}

	add_standard_creation_menu(doc) {
		const me = this;
		if (doc.status !== "On Hold") {
			const items_are_deliverable = doc.items.some(
				(item) => item.delivered_by_supplier === 0 && item.qty > flt(item.delivered_qty)
			);
			const allow_delivery =
				(doc.has_unit_price_items || items_are_deliverable) && !doc.skip_delivery_note;

			if (doc.is_subcontracted) {
				if (!doc.items.every((item) => item.qty == item.subcontracted_qty)) {
					this.frm.add_custom_button(
						__("Subcontracting Inward Order"),
						() => {
							me.make_subcontracting_inward_order();
						},
						__("Create")
					);
				}
			}

			if (
				(!doc.__onload || !doc.__onload.has_reserved_stock) &&
				flt(doc.per_picked) < 100 &&
				flt(doc.per_delivered) < 100 &&
				frappe.model.can_create("Pick List") &&
				!doc.is_subcontracted
			) {
				this.frm.add_custom_button(__("Pick List"), () => this.create_pick_list(), __("Create"));
			}

			const order_is_a_sale = ["Sales", "Shopping Cart"].indexOf(doc.order_type) !== -1;
			const order_is_maintenance = ["Maintenance"].indexOf(doc.order_type) !== -1;
			// order type has been customised then show all the action buttons
			const order_is_a_custom_sale =
				["Sales", "Shopping Cart", "Maintenance"].indexOf(doc.order_type) === -1;

			// delivery note
			if (
				flt(doc.per_delivered) < 100 &&
				(order_is_a_sale || order_is_a_custom_sale) &&
				allow_delivery
			) {
				if (frappe.model.can_create("Delivery Note")) {
					this.frm.add_custom_button(
						__("Delivery Note"),
						() => this.make_delivery_note_based_on_delivery_date(true),
						__("Create")
					);
				}

				if (
					!doc.production_route_stage &&
					frappe.model.can_create("Work Order") &&
					!doc.is_subcontracted
				) {
					this.frm.add_custom_button(__("Work Order"), () => this.make_work_order(), __("Create"));
				}

				if (
					!doc.production_route_stage &&
					frappe.model.can_create("Production Plan") &&
					!doc.is_subcontracted
				) {
					this.frm.add_custom_button(
						__("Production Plan"),
						() => this.make_production_plan(),
						__("Create")
					);
				}
			}

			// sales invoice
			if (
				(flt(doc.per_billed) < 100 && frappe.model.can_create("Sales Invoice")) ||
				doc.is_subcontracted
			) {
				this.frm.add_custom_button(__("Sales Invoice"), () => me.make_sales_invoice(), __("Create"));
			}

			// material request
			if (
				!doc.production_route_stage &&
				(!doc.order_type ||
					((order_is_a_sale || order_is_a_custom_sale) && flt(doc.per_delivered) < 100)) &&
				frappe.model.can_create("Material Request") &&
				!doc.is_subcontracted
			) {
				if (!doc.is_subcontracted) {
					this.frm.add_custom_button(
						__("Material Request"),
						() => this.make_material_request(),
						__("Create")
					);
				}
				this.frm.add_custom_button(
					__("Request for Raw Materials"),
					() => this.make_raw_material_request(),
					__("Create")
				);
			}

			// Make Purchase Order
			if (
				!this.frm.doc.is_internal_customer &&
				frappe.model.can_create("Purchase Order") &&
				!doc.is_subcontracted
			) {
				this.frm.add_custom_button(
					__("Purchase Order"),
					() => this.make_purchase_order(),
					__("Create")
				);
			}

			// maintenance
			if (flt(doc.per_delivered) < 100 && (order_is_maintenance || order_is_a_custom_sale)) {
				if (frappe.model.can_create("Maintenance Visit")) {
					this.frm.add_custom_button(
						__("Maintenance Visit"),
						() => this.make_maintenance_visit(),
						__("Create")
					);
				}
				if (frappe.model.can_create("Maintenance Schedule")) {
					this.frm.add_custom_button(
						__("Maintenance Schedule"),
						() => this.make_maintenance_schedule(),
						__("Create")
					);
				}
			}

			// project
			if (flt(doc.per_delivered) < 100 && frappe.model.can_create("Project")) {
				this.frm.add_custom_button(__("Project"), () => this.make_project(), __("Create"));
			}

			if (
				doc.docstatus === 1 &&
				!doc.inter_company_order_reference &&
				frappe.model.can_create("Purchase Order")
			) {
				let me = this;
				let internal = me.frm.doc.is_internal_customer;
				if (internal) {
					let button_label =
						me.frm.doc.company === me.frm.doc.represents_company
							? __("Internal Purchase Order")
							: __("Inter Company Purchase Order");

					me.frm.add_custom_button(
						button_label,
						function () {
							me.make_inter_company_order();
						},
						__("Create")
					);
				}
			}
		}

		// payment request
		if (flt(doc.per_billed) < 100 + frappe.boot.sysdefaults.over_billing_allowance) {
			if (frappe.boot.user.in_create.includes("Payment Request")) {
				this.frm.add_custom_button(
					__("Payment Request"),
					() => this.make_payment_request_with_schedule(),
					__("Create")
				);
			}

			if (frappe.model.can_create("Payment Entry")) {
				this.frm.add_custom_button(__("Payment"), () => this.make_payment_entry(), __("Create"));
			}
		}
	}

	items_add(doc, cdt, cdn) {
		const row = frappe.get_doc(cdt, cdn);
		const field_copy = [];
		if (doc.project) {
			frappe.model.set_value(cdt, cdn, "project", doc.project);
		} else {
			field_copy.push("project");
		}
		if (doc.delivery_date) {
			frappe.model.set_value(cdt, cdn, "delivery_date", doc.delivery_date);
		} else {
			field_copy.push("delivery_date");
		}
		if (field_copy.length) {
			this.frm.script_manager.copy_from_first_row("items", row, field_copy);
		}
	}

	create_pick_list() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.create_pick_list",
			frm: this.frm,
		});
	}

	make_work_order() {
		var me = this;
		me.frm.call({
			method: "erpnext.selling.doctype.sales_order.sales_order.get_work_order_items",
			args: {
				sales_order: this.frm.docname,
			},
			freeze: true,
			callback: function (r) {
				if (r.message.length === 0) {
					frappe.msgprint({
						title: __("Work Order not created"),
						message: __(
							"No Items with Bill of Materials to Manufacture or all items already manufactured"
						),
						indicator: "orange",
					});
					return;
				} else {
					const fields = [
						{
							label: __("Items"),
							fieldtype: "Table",
							fieldname: "items",
							cannot_add_rows: true,
							description: __("Select BOM and Qty for Production"),
							fields: [
								{
									fieldtype: "Link",
									fieldname: "item_code",
									options: "Item",
									label: __("Item Code"),
									in_list_view: 1,
									read_only: 1,
								},
								{
									fieldtype: "Data",
									fieldname: "item_name",
									label: __("Item Name"),
									in_list_view: 1,
									read_only: 1,
									fetch_from: "item_code.item_name",
								},
								{
									fieldtype: "Link",
									fieldname: "bom",
									options: "BOM",
									reqd: 1,
									label: __("Select BOM"),
									in_list_view: 1,
									get_query: function (doc) {
										return { filters: { item: doc.item_code } };
									},
								},
								{
									fieldtype: "Float",
									fieldname: "pending_qty",
									reqd: 1,
									label: __("Qty"),
									in_list_view: 1,
								},
								{
									fieldtype: "Data",
									fieldname: "sales_order_item",
									reqd: 1,
									label: __("Sales Order Item"),
									hidden: 1,
									read_only: 1,
								},
							],
							data: r.message,
							get_data: () => {
								return r.message;
							},
						},
					];
					var d = new frappe.ui.Dialog({
						title: __("Select Items to Manufacture"),
						fields: fields,
						primary_action: function () {
							var data = { items: d.fields_dict.items.grid.get_selected_children() };
							if (!data.items.length) {
								frappe.throw(__("Please select atleast one item to continue"));
							}
							me.frm.call({
								method: "make_work_orders",
								args: {
									items: data,
									company: me.frm.doc.company,
									sales_order: me.frm.docname,
									project: me.frm.project,
								},
								freeze: true,
								callback: function (r) {
									if (r.message) {
										frappe.msgprint({
											message: __("Work Orders Created: {0}", [
												r.message
													.map(function (d) {
														return repl(
															'<a href="/app/work-order/%(name)s">%(name)s</a>',
															{ name: d }
														);
													})
													.join(", "),
											]),
											indicator: "green",
										});
									}
									d.hide();
								},
							});
						},
						primary_action_label: __("Create"),
					});
					d.show();
				}
			},
		});
	}

	make_production_plan() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_production_plan",
			frm: this.frm,
		});
	}

	order_type() {
		this.toggle_delivery_date();
	}

	tc_name() {
		this.get_terms();
	}

	make_material_request() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_material_request",
			frm: this.frm,
		});
	}

	skip_delivery_note() {
		this.toggle_delivery_date();
	}

	toggle_delivery_date() {
		this.frm.fields_dict.items.grid.toggle_reqd(
			"delivery_date",
			this.frm.doc.order_type == "Sales" && !this.frm.doc.skip_delivery_note
		);
	}

	make_raw_material_request() {
		var me = this;
		this.frm.call({
			method: "erpnext.selling.doctype.sales_order.sales_order.get_work_order_items",
			args: {
				sales_order: this.frm.docname,
				for_raw_material_request: 1,
			},
			callback: function (r) {
				if (!r.message) {
					frappe.msgprint({
						message: __("No Items with Bill of Materials."),
						indicator: "orange",
					});
					return;
				} else {
					me.make_raw_material_request_dialog(r);
				}
			},
		});
	}

	make_raw_material_request_dialog(r) {
		var me = this;
		r.message.forEach((item) => (item.__checked = 1));
		var fields = [
			{ fieldtype: "Check", fieldname: "include_exploded_items", label: __("Include Exploded Items") },
			{
				fieldtype: "Check",
				fieldname: "ignore_existing_ordered_qty",
				label: __("Ignore Existing Ordered Qty"),
			},
			{
				fieldtype: "Table",
				fieldname: "items",
				description: __("Finished Goods"),
				cannot_delete_rows: true,
				fields: [
					{
						fieldtype: "Read Only",
						fieldname: "item_code",
						label: __("Item Code"),
						in_list_view: 1,
					},
					{
						fieldtype: "Link",
						fieldname: "warehouse",
						options: "Warehouse",
						label: __("For Warehouse"),
						in_list_view: 1,
					},
					{
						fieldtype: "Link",
						fieldname: "bom",
						options: "BOM",
						reqd: 1,
						label: __("BOM"),
						in_list_view: 1,
						get_query: function (doc) {
							return { filters: { item: doc.item_code } };
						},
					},
					{
						fieldtype: "Float",
						fieldname: "required_qty",
						reqd: 1,
						label: __("Qty"),
						in_list_view: 1,
					},
				],
				data: r.message,
				get_data: function () {
					return r.message;
				},
			},
		];
		var d = new frappe.ui.Dialog({
			title: __("Items for Raw Material Request"),
			fields: fields,
			primary_action: function () {
				var data = d.get_values();
				me.frm.call({
					method: "erpnext.selling.doctype.sales_order.sales_order.make_raw_material_request",
					args: {
						items: data,
						company: me.frm.doc.company,
						sales_order: me.frm.docname,
						project: me.frm.doc.project,
					},
					freeze: true,
					callback: function (r) {
						if (r.message) {
							frappe.msgprint(
								__("Material Request {0} submitted.", [
									'<a href="/app/material-request/' +
										r.message.name +
										'">' +
										r.message.name +
										"</a>",
								])
							);
						}
						d.hide();
						me.frm.reload_doc();
					},
				});
			},
			primary_action_label: __("Create"),
		});
		d.show();
	}

	make_delivery_note_based_on_delivery_date(for_reserved_stock = false) {
		var me = this;

		var delivery_dates = this.frm.doc.items.map((i) => i.delivery_date);
		delivery_dates = [...new Set(delivery_dates)];

		var today = new Date();

		var item_grid = this.frm.fields_dict["items"].grid;
		if (!item_grid.get_selected().length && delivery_dates.length > 1) {
			var dialog = new frappe.ui.Dialog({
				title: __("Select Items based on Delivery Date"),
				fields: [{ fieldtype: "HTML", fieldname: "dates_html" }],
			});

			var html = $(`
				<div style="border: 1px solid #d1d8dd">
					<div class="list-item list-item--head">
						<div class="list-item__content list-item__content--flex-2">
							${__("Delivery Date")}
						</div>
					</div>
					${delivery_dates
						.map(
							(date) => `
						<div class="list-item">
							<div class="list-item__content list-item__content--flex-2">
								<label>
								<input
									type="checkbox"
									data-date="${date}"
									${frappe.datetime.get_day_diff(new Date(date), today) > 0 ? "" : 'checked="checked"'}
								/>
								${frappe.datetime.str_to_user(date)}
								</label>
							</div>
						</div>
					`
						)
						.join("")}
				</div>
			`);

			var wrapper = dialog.fields_dict.dates_html.$wrapper;
			wrapper.html(html);

			dialog.set_primary_action(__("Select"), function () {
				var dates = wrapper
					.find("input[type=checkbox]:checked")
					.map((i, el) => $(el).attr("data-date"))
					.toArray();

				if (!dates) return;

				me.make_delivery_note(dates, for_reserved_stock);
				dialog.hide();
			});
			dialog.show();
		} else {
			this.make_delivery_note([], for_reserved_stock);
		}
	}

	make_delivery_note(delivery_dates, for_reserved_stock = false) {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_delivery_note",
			frm: this.frm,
			args: {
				delivery_dates,
				for_reserved_stock: for_reserved_stock,
			},
			freeze: true,
			freeze_message: __("Creating Delivery Note ..."),
		});
	}

	make_sales_invoice() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
			frm: this.frm,
		});
	}

	make_maintenance_schedule() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_maintenance_schedule",
			frm: this.frm,
		});
	}

	make_project() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_project",
			frm: this.frm,
		});
	}

	make_inter_company_order() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_inter_company_purchase_order",
			frm: this.frm,
		});
	}

	make_maintenance_visit() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_maintenance_visit",
			frm: this.frm,
		});
	}

	make_purchase_order() {
		let pending_items = this.frm.doc.items.some((item) => {
			const pending_qty = flt(item.stock_qty) - this.get_ordered_qty(item, this.frm.doc);
			return pending_qty > 0;
		});
		if (!pending_items) {
			frappe.throw({
				message: __("Purchase Order already created for all Sales Order items"),
				title: __("Note"),
			});
		}

		var me = this;
		var dialog = new frappe.ui.Dialog({
			title: __("Select Items"),
			size: "large",
			fields: [
				{
					fieldname: "set_supplier",
					fieldtype: "Link",
					label: __("Set Supplier"),
					options: "Supplier",
					onchange: function () {
						let supplier = dialog.get_value("set_supplier");
						let items_table = dialog.fields_dict.items_for_po.grid;
						let selected_items = items_table.get_selected_children();

						selected_items.forEach((item) => {
							item.supplier = supplier;
							items_table.refresh();
						});
					},
				},
				{
					fieldtype: "Column Break",
				},
				{
					fieldtype: "Section Break",
				},
				{
					fieldname: "items_for_po",
					fieldtype: "Table",
					label: __("Select Items"),
					cannot_add_rows: true,
					cannot_delete_rows: true,
					fields: [
						{
							fieldtype: "Data",
							fieldname: "item_code",
							label: __("Item"),
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldtype: "Data",
							fieldname: "item_name",
							label: __("Item name"),
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldtype: "Float",
							fieldname: "pending_qty",
							label: __("Pending Qty"),
							read_only: 1,
							in_list_view: 1,
						},
						{
							fieldtype: "Link",
							read_only: 1,
							fieldname: "uom",
							label: __("UOM"),
							options: "UOM",
							in_list_view: 1,
						},
						{
							fieldtype: "Link",
							fieldname: "supplier",
							label: __("Supplier"),
							reqd: 1,
							options: "Supplier",
							in_list_view: 1,
						},
					],
				},
			],
			primary_action_label: __("Create Purchase Order"),
			primary_action(args) {
				if (!args) return;

				let selected_items = dialog.fields_dict.items_for_po.grid.get_selected_children();
				if (selected_items.length == 0) {
					frappe.throw({
						message: "Please select Items from the Table",
						title: __("Items Required"),
						indicator: "blue",
					});
				}

				if (selected_items.some((item) => !item.supplier)) {
					frappe.throw({
						message: __("Supplier is required for all selected Items"),
						title: __("Supplier Required"),
						indicator: "blue",
					});
				}

				dialog.hide();
				return frappe.call({
					method: "erpnext.selling.doctype.sales_order.sales_order.make_purchase_order",
					freeze_message: __("Creating Purchase Order ..."),
					args: {
						source_name: me.frm.doc.name,
						selected_items: selected_items,
					},
					freeze: true,
					callback: function (r) {
						if (!r.exc) {
							if (r.message.length == 1) {
								frappe.model.sync(r.message[0]);
								frappe.set_route("Form", r.message[0].doctype, r.message[0].name);
							} else {
								frappe.route_options = {
									sales_order: me.frm.doc.name,
								};
								frappe.set_route("List", "Purchase Order");
							}
						}
					},
				});
			},
		});

		function set_po_items_data(dialog) {
			let po_items = [];
			me.frm.doc.items.forEach((d) => {
				let ordered_qty = me.get_ordered_qty(d, me.frm.doc);
				let pending_qty = (flt(d.stock_qty) - ordered_qty) / flt(d.conversion_factor);
				if (pending_qty > 0) {
					po_items.push({
						name: d.name,
						item_name: d.item_name,
						item_code: d.item_code,
						pending_qty: pending_qty,
						uom: d.uom,
						supplier: d.supplier,
					});
				}
			});

			dialog.fields_dict["items_for_po"].df.data = po_items;
			dialog.get_field("items_for_po").refresh();
		}

		set_po_items_data(dialog);
		dialog.get_field("items_for_po").refresh();
		dialog.wrapper.find(".grid-heading-row .grid-row-check").click();
		dialog.show();
	}

	get_ordered_qty(item, so) {
		let ordered_qty = item.ordered_qty;
		if (so.packed_items && so.packed_items.length) {
			// calculate ordered qty based on packed items in case of product bundle
			let packed_items = so.packed_items.filter((pi) => pi.parent_detail_docname == item.name);
			if (packed_items && packed_items.length) {
				const all_packed_items_ordered = packed_items.every(
					(pi) => flt(pi.ordered_qty) >= flt(pi.qty)
				);
				ordered_qty = all_packed_items_ordered ? item.stock_qty : 0;
			}
		}
		return ordered_qty;
	}

	hold_sales_order() {
		var me = this;
		var d = new frappe.ui.Dialog({
			title: __("Reason for Hold"),
			fields: [
				{
					fieldname: "reason_for_hold",
					fieldtype: "Text",
					reqd: 1,
				},
			],
			primary_action: function () {
				var data = d.get_values();
				frappe.call({
					method: "frappe.desk.form.utils.add_comment",
					args: {
						reference_doctype: me.frm.doctype,
						reference_name: me.frm.docname,
						content: __("Reason for hold:") + " " + data.reason_for_hold,
						comment_email: frappe.session.user,
						comment_by: frappe.session.user_fullname,
					},
					callback: function (r) {
						if (!r.exc) {
							me.update_status("Hold", "On Hold");
							d.hide();
						}
					},
				});
			},
		});
		d.show();
	}
	close_sales_order() {
		this.frm.cscript.update_status("Close", "Closed");
	}
	update_status(label, status) {
		var doc = this.frm.doc;
		var me = this;
		frappe.ui.form.is_saving = true;
		frappe.call({
			method: "erpnext.selling.doctype.sales_order.sales_order.update_status",
			args: { status: status, name: doc.name },
			callback: function (r) {
				me.frm.reload_doc();
			},
			always: function () {
				frappe.ui.form.is_saving = false;
			},
		});
	}

	make_subcontracting_inward_order() {
		frappe.model.open_mapped_doc({
			method: "erpnext.selling.doctype.sales_order.sales_order.make_subcontracting_inward_order",
			frm: this.frm,
			freeze_message: __("Creating Subcontracting Inward Order ..."),
		});
	}
};

extend_cscript(cur_frm.cscript, new erpnext.selling.SalesOrderController({ frm: cur_frm }));

erpnext.selling.setup_bpak_create_button = function (frm) {
	const grid = frm.fields_dict.bpaks && frm.fields_dict.bpaks.grid;
	if (!grid) return;
	if (!frm.doc.delivered_in_bpaks || frm.doc.docstatus !== 0) {
		grid.custom_buttons && grid.custom_buttons[__("Create new BpAK")]?.hide();
		grid.custom_buttons && grid.custom_buttons[__("Refresh Items")]?.hide();
		return;
	}
	if (grid.custom_buttons && grid.custom_buttons[__("Create new BpAK")]) {
		grid.custom_buttons[__("Create new BpAK")].show();
	} else {
		grid.add_custom_button(__("Create new BpAK"), () => {
			erpnext.selling.open_bpak_create_dialog(frm);
		});
	}
	if (grid.custom_buttons && grid.custom_buttons[__("Refresh Items")]) {
		grid.custom_buttons[__("Refresh Items")].show();
	} else {
		grid.add_custom_button(__("Refresh Items"), () => {
			erpnext.selling.refresh_items_from_bpaks(frm);
		});
	}
};

erpnext.selling.refresh_items_from_bpaks = function (frm) {
	const bpak_rows = (frm.doc.bpaks || [])
		.filter((r) => r.bpak)
		.map((r) => ({ name: r.name, bpak: r.bpak }));
	if (!bpak_rows.length) {
		frappe.msgprint(__("No BpAK linked to this Sales Order."));
		return;
	}
	frappe.call({
		method: "erpnext.selling.doctype.sales_order.sales_order.aggregate_bpak_planned_items",
		args: { bpak_rows: bpak_rows },
		freeze: true,
		freeze_message: __("Refreshing items..."),
		callback: (r) => {
			const aggregated = r.message || [];
			const planned_by_key = {};
			aggregated.forEach((p) => {
				planned_by_key[`${p.bpak_row}::${p.item_code}`] = p;
			});

			const kept = [];
			const seen = new Set();
			(frm.doc.items || []).forEach((row) => {
				if (!row.bpak_row) {
					kept.push(row);
					return;
				}
				const key = `${row.bpak_row}::${row.item_code}`;
				const planned = planned_by_key[key];
				if (!planned) return;
				if (Number(row.qty || 0) !== Number(planned.qty || 0)) {
					row.qty = planned.qty;
				}
				kept.push(row);
				seen.add(key);
			});
			frm.doc.items = kept;
			(frm.doc.items || []).forEach((row, i) => {
				row.idx = i + 1;
			});

			const to_add = aggregated.filter((p) => !seen.has(`${p.bpak_row}::${p.item_code}`));
			const promises = to_add.map((p) => {
				const it = frm.add_child("items", {
					item_code: p.item_code,
					qty: p.qty,
					uom: p.uom,
					bpak_row: p.bpak_row,
				});
				return frm.script_manager.trigger("item_code", it.doctype, it.name).then(() => {
					frappe.model.set_value(it.doctype, it.name, "qty", p.qty);
					if (p.uom) {
						frappe.model.set_value(it.doctype, it.name, "uom", p.uom);
					}
					frappe.model.set_value(it.doctype, it.name, "bpak_row", p.bpak_row);
				});
			});

			Promise.all(promises).then(() => {
				frm.refresh_field("items");
				frappe.show_alert({
					message: __("Items refreshed from {0} BpAK(s)", [bpak_rows.length]),
					indicator: "green",
				});
			});
		},
	});
};

erpnext.selling.open_bpak_create_dialog = function (frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Create new BpAK"),
		size: "large",
		fields: [
			{
				fieldname: "bpak_template",
				fieldtype: "Link",
				label: __("BpAK Template"),
				options: "BpAK Template",
				reqd: 1,
			},
			{
				fieldname: "items",
				fieldtype: "Table",
				label: __("Planned Items"),
				cannot_add_rows: false,
				in_place_edit: true,
				data: [],
				fields: [
					{
						fieldtype: "Link",
						fieldname: "item_code",
						options: "Item",
						label: __("Item"),
						in_list_view: 1,
						reqd: 1,
						columns: 4,
					},
					{
						fieldtype: "Float",
						fieldname: "qty",
						label: __("Qty"),
						in_list_view: 1,
						reqd: 1,
						default: 1,
						columns: 2,
					},
					{
						fieldtype: "Link",
						fieldname: "uom",
						options: "UOM",
						label: __("UOM"),
						in_list_view: 1,
						fetch_from: "item_code.stock_uom",
						columns: 2,
					},
				],
			},
		],
		primary_action_label: __("Create & Attach"),
		primary_action: (values) => {
			if (!values.items || !values.items.length) {
				frappe.msgprint(__("Add at least one item."));
				return;
			}
			frappe.call({
				method: "erpnext.stock.doctype.bpak.bpak.create_and_attach",
				args: {
					bpak_template: values.bpak_template,
					items: values.items,
					sales_order: frm.is_new() ? null : frm.doc.name,
					customer: frm.doc.customer,
				},
				freeze: true,
				freeze_message: __("Creating BpAK..."),
				callback: (r) => {
					if (!r.message) return;
					const bpak_row = frm.add_child("bpaks", { bpak: r.message.name });
					frm.script_manager.trigger("bpak", bpak_row.doctype, bpak_row.name);
					(r.message.planned_items || []).forEach((p) => {
						const it = frm.add_child("items", {
							item_code: p.item_code,
							qty: p.qty,
							uom: p.uom,
							bpak_row: bpak_row.name,
						});
						frm.script_manager.trigger("item_code", it.doctype, it.name);
					});
					frm.refresh_field("bpaks");
					frm.refresh_field("items");
					dialog.hide();
					frappe.show_alert({
						message: __("BpAK {0} created and attached", [r.message.name]),
						indicator: "green",
					});
				},
			});
		},
	});
	dialog.show();
};

erpnext.selling.add_bpak_buttons = function (frm) {
	if (!frm.doc.delivered_in_bpaks || frm.is_new() || frm.doc.docstatus !== 1) return;
	frm.add_custom_button(__("Refresh BpAK"), () => {
		frappe.call({
			method: "erpnext.stock.doctype.bpak.bpak.refresh_bpak_aggregates",
			args: { sales_order: frm.doc.name },
			freeze: true,
			callback: () => frm.reload_doc(),
		});
	});
};

erpnext.selling.render_bpak_progress = function (frm) {
	let wrapper = frm.fields_dict.bpak_progress_html && frm.fields_dict.bpak_progress_html.$wrapper;
	if (!wrapper) return;
	if (frm.is_new() || !frm.doc.delivered_in_bpaks) {
		wrapper.empty();
		return;
	}
	frappe.call({
		method: "erpnext.selling.doctype.sales_order.sales_order.get_bpak_progress",
		args: { sales_order: frm.doc.name },
		callback: function (r) {
			let rows = r.message || [];
			if (!rows.length) {
				wrapper.html(`<p class="text-muted">${__("No BpAK linked.")}</p>`);
				return;
			}
			let html = `<table class="table table-bordered">
				<thead><tr>
					<th>${__("BpAK")}</th>
					<th>${__("Serial No")}</th>
					<th>${__("Status")}</th>
					<th class="text-right">${__("Expected")}</th>
					<th class="text-right">${__("Packed")}</th>
					<th class="text-right">${__("Packages")}</th>
				</tr></thead><tbody>`;
			rows.forEach((r) => {
				let bpak_link = `<a href="/app/bpak/${encodeURIComponent(r.bpak)}">${frappe.utils.escape_html(
					r.bpak
				)}</a>`;
				let pkg_link = r.package_count
					? `<a href="/app/package/view/list?bpak=${encodeURIComponent(r.bpak)}">${
							r.package_count
					  }</a>`
					: "0";
				let packed_cell = r.planned_qty ? `${r.packed_qty} / ${r.planned_qty}` : r.packed_qty;
				html += `<tr>
					<td>${bpak_link}</td>
					<td>${frappe.utils.escape_html(r.serial_no || "")}</td>
					<td>${frappe.utils.escape_html(r.status || "")}</td>
					<td class="text-right">${r.planned_qty}</td>
					<td class="text-right">${packed_cell}</td>
					<td class="text-right">${pkg_link}</td>
				</tr>`;
			});
			html += "</tbody></table>";
			wrapper.html(html);
		},
	});
};

function setup_sales_order_barcode(frm) {
	if (frm.is_new() || !frm.doc.name) return;

	const section = frm.fields_dict.customer_section;
	const $section = section && $(section.wrapper);
	if (!$section || !$section.length) return;

	let $mount = $section.find(".sales-order-barcode-mount");
	if (!$mount.length) {
		$mount = $(`<div class="sales-order-barcode-mount" style="margin: 10px 0 0; width: 100%;"></div>`);
		$section.find(".section-body").first().after($mount);
	}

	if (!frm._barcode_field) {
		frm._barcode_field = new erpnext.BarcodeField({
			frm,
			barcode_type: "CODE128",
			format: "CODE128",
			$mount,
			value_getter: () => frm.doc.name,
		});
	}
	frm._barcode_field.refresh();
}

function setup_sales_order_print_labels(frm) {
	if (frm.is_new() || !frappe.model.can_read("Label Template")) return;
	frappe.call({
		method: "frappe.client.get_list",
		args: {
			doctype: "Label Template",
			filters: { reference_doctype: "Sales Order" },
			fields: ["name"],
		},
		callback: function (r) {
			let templates = (r.message || []).map((t) => ({ label_template: t.name }));
			if (!templates.length) return;
			frm.page.add_menu_item(__("Print Labels"), function () {
				erpnext.utils.open_simple_label_print_dialog({
					doctype: "Sales Order",
					doc_name: frm.doc.name,
					label_templates: templates,
				});
			});
		},
	});
}

erpnext.selling.setup_attachment_buttons = function (frm) {
	if (frm.doc.docstatus !== 0) return;
	frm.add_custom_button(
		__("Add Package"),
		function () {
			erpnext.selling.open_pick_dialog(frm, "Package", "packages", "package");
		},
		__("Get Items From")
	);
	frm.add_custom_button(
		__("Add Pallet"),
		function () {
			erpnext.selling.open_pick_dialog(frm, "Pallet", "pallets", "pallet");
		},
		__("Get Items From")
	);
};

erpnext.selling.open_pick_dialog = function (frm, doctype, table_field, link_field) {
	let d = new frappe.ui.Dialog({
		title: __("Add {0}", [doctype]),
		fields: [
			{
				fieldname: link_field,
				fieldtype: "Link",
				label: __(doctype),
				options: doctype,
				reqd: 1,
				get_query: function () {
					return {
						filters: {
							docstatus: 1,
							status: ["!=", "Cancelled"],
						},
					};
				},
			},
		],
		primary_action_label: __("Add"),
		primary_action: function (values) {
			let exists = (frm.doc[table_field] || []).some((r) => r[link_field] === values[link_field]);
			if (exists) {
				frappe.show_alert({
					message: __("{0} already attached", [values[link_field]]),
					indicator: "orange",
				});
				d.hide();
				return;
			}
			let row = frm.add_child(table_field, { [link_field]: values[link_field] });
			frm.refresh_field(table_field);
			frm.dirty();
			d.hide();
			frm.save().then(() => {
				frappe.show_alert({
					message: __("{0} attached: {1}", [doctype, values[link_field]]),
					indicator: "green",
				});
			});
		},
	});
	d.show();
};

erpnext.selling.render_attachment_tree = function (frm) {
	// tree rendered inside render_attachment_progress using backend tree data
};

erpnext.selling.build_tree_html = function (tree) {
	if (!tree) return "";
	let pkgs = (tree.pallets || []).length + (tree.bpaks || []).length + (tree.packages || []).length;
	if (!pkgs) {
		return `<div class="text-muted small">${__("No Package/BpAK/Pallet attachments")}</div>`;
	}
	let html = `<div class="attachment-tree small" style="margin-bottom:8px;"><b>${__(
		"Attachment Tree"
	)}</b><ul>`;

	const render_pkg = (p, indent_label) => {
		let items_html = (p.items || [])
			.map((it) => {
				let sn = it.serial_no
					? ` <span class="text-muted">[${frappe.utils.escape_html(it.serial_no)}]</span>`
					: "";
				return `<li>${frappe.utils.escape_html(it.item_code)} × ${it.qty}${sn}</li>`;
			})
			.join("");
		return `<li>📋 ${indent_label}: <b>${p.name}</b> <span class="indicator-pill ${
			p.status === "Shipped" ? "green" : p.status === "Packed" ? "blue" : "orange"
		}">${p.status || ""}</span>
			<ul>${items_html}</ul></li>`;
	};

	(tree.pallets || []).forEach((pl) => {
		html += `<li>🟫 ${__("Pallet")}: <b>${pl.name}</b> <span class="indicator-pill ${
			pl.status === "Shipped" ? "green" : pl.status === "Packed" ? "blue" : "orange"
		}">${pl.status || ""}</span><ul>`;
		(pl.packages || []).forEach((p) => {
			html += render_pkg(p, __("Package"));
		});
		html += `</ul></li>`;
	});

	(tree.bpaks || []).forEach((b) => {
		html += `<li>🔖 BpAK: <b>${b.name}</b> <span class="indicator-pill blue">${
			b.status || ""
		}</span><ul>`;
		(b.packages || []).forEach((p) => {
			html += render_pkg(p, __("Package"));
		});
		(b.planned || []).forEach((it) => {
			html += `<li>📝 ${__("Planned")}: ${frappe.utils.escape_html(it.item_code)} × ${it.qty}</li>`;
		});
		html += `</ul></li>`;
	});

	(tree.packages || []).forEach((p) => {
		html += render_pkg(p, __("Package"));
	});

	html += `</ul></div>`;
	return html;
};

erpnext.selling.render_attachment_progress = function (frm) {
	if (frm.is_new()) return;
	let wrapper = frm.fields_dict.attachment_tree_html && frm.fields_dict.attachment_tree_html.$wrapper;
	if (!wrapper) return;
	const doc = frm.doc;
	frappe.call({
		method: "erpnext.selling.doctype.sales_order.progress.get_attachment_progress",
		args: { sales_order: doc.name },
		callback: function (r) {
			if (frm.doc !== doc) return;
			let data = r.message || {};
			erpnext.sales_order_form?.update_attachment_progress(frm, data);
			if (!data.rows) return;

			if (data.total_planned || data.total_attached) {
				frm.dashboard.add_indicator(
					__("Packed: {0} / {1} ({2}%)", [
						data.total_attached,
						data.total_planned,
						data.overall_pct,
					]),
					data.overall_pct >= 100 ? "green" : data.overall_pct > 0 ? "orange" : "red"
				);
			}
			if (data.package_count) {
				let ps = data.package_status || {};
				frm.dashboard.add_indicator(
					__("Packages: {0} (Packed {1}, Shipped {2})", [
						data.package_count,
						ps.Packed || 0,
						ps.Shipped || 0,
					]),
					ps.Shipped === data.package_count
						? "green"
						: ps.Packed + ps.Shipped === data.package_count
						? "blue"
						: "orange"
				);
			}
			if (data.pallet_count) {
				let ls = data.pallet_status || {};
				frm.dashboard.add_indicator(
					__("Pallets: {0} (Packed {1}, Shipped {2})", [
						data.pallet_count,
						ls.Packed || 0,
						ls.Shipped || 0,
					]),
					"blue"
				);
			}
			if (data.bpak_count) {
				frm.dashboard.add_indicator(__("BpAKs: {0}", [data.bpak_count]), "blue");
			}

			wrapper.empty();
			wrapper.append(erpnext.selling.build_tree_html(data.tree));
			let html = `<div class="attachment-progress small" style="margin-top:8px;">
				<b>${__("Packing Progress")}</b>
				<table class="table table-condensed table-bordered" style="margin-top:4px;">
					<thead><tr>
						<th>${__("Item")}</th>
						<th class="text-right">${__("Planned")}</th>
						<th class="text-right">${__("Attached")}</th>
						<th class="text-right">${__("Remaining")}</th>
						<th class="text-right">${__("Over", null, "Packing Progress")}</th>
						<th style="width:140px;">${__("Progress")}</th>
					</tr></thead><tbody>`;
			data.rows.forEach((row) => {
				let color = row.pct >= 100 ? "#28a745" : row.pct > 0 ? "#ffc107" : "#dc3545";
				html += `<tr>
					<td>${frappe.utils.escape_html(row.item_code)}</td>
					<td class="text-right">${row.planned}</td>
					<td class="text-right">${row.attached}</td>
					<td class="text-right">${row.remaining}</td>
					<td class="text-right">${row.over ? `<span style="color:#dc3545;">${row.over}</span>` : 0}</td>
					<td>
						<div style="background:#eee;height:14px;border-radius:3px;overflow:hidden;">
							<div style="background:${color};width:${Math.min(row.pct, 100)}%;height:100%;"></div>
						</div>
						<small>${row.pct}%</small>
					</td>
				</tr>`;
			});
			html += `</tbody></table></div>`;
			wrapper.append(html);
		},
		error: function () {
			if (frm.doc === doc) erpnext.sales_order_form?.update_attachment_progress(frm, {});
		},
	});
};

function prevent_past_delivery_dates(frm) {
	if (frm.doc.transaction_date) {
		frm.fields_dict["delivery_date"].datepicker?.update({
			minDate: new Date(frm.doc.transaction_date),
		});
	}
}
