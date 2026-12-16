frappe.ui.form.on("Consolidated Purchase Order", {
	setup(frm) {
		$(frm.wrapper).on("grid-row-render.procurement", (event, grid_row) => {
			if (grid_row.grid.df.fieldname === "items") render_item_like(frm, grid_row);
			if (grid_row.grid.df.fieldname === "supplier_invoices")
				render_supplier_invoice_reference(frm, grid_row);
		});
		frm.page.wrapper.css("--page-max-width", "1280px");
		frappe.meta.get_docfield(
			"Consolidated Purchase Supplier Invoice",
			"invoice_pdf",
			frm.doc.name
		).formatter = (value, df, options, doc) => {
			const file_name = doc.invoice_document || get_file_name(doc.invoice_pdf);
			if (!file_name || !doc.invoice_pdf) return "";
			return `<a href="${frappe.utils.escape_html(
				doc.invoice_pdf
			)}" target="_blank">${frappe.utils.escape_html(file_name)}</a>`;
		};
		frappe.meta.get_docfield(
			"Consolidated Purchase Delivery Note",
			"delivery_note_document",
			frm.doc.name
		).formatter = (value, df, options, doc) => {
			const file_name = value || get_file_name(doc.delivery_note_file);
			if (!file_name || !doc.delivery_note_file) return "";
			return `<a href="${frappe.utils.escape_html(
				doc.delivery_note_file
			)}" target="_blank">${frappe.utils.escape_html(file_name)}</a>`;
		};
		frm.set_query("supplier", "supplier_invoices", () => ({
			filters: {
				name: ["in", get_order_suppliers(frm)],
			},
		}));
		frm.set_query("supplier", "delivery_notes", () => ({
			filters: {
				name: ["in", get_order_suppliers(frm)],
			},
		}));
		frm.set_query("supplier", "items", (doc, cdt, cdn) =>
			get_supplier_pair_query(locals[cdt][cdn].related_supplier, "supplier")
		);
		frm.set_query("related_supplier", "items", (doc, cdt, cdn) =>
			get_supplier_pair_query(locals[cdt][cdn].supplier, "related_supplier")
		);
		frm.set_query("set_warehouse", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		}));
	},

	refresh(frm) {
		render_item_like_header(frm);
		set_procurement_status_indicator(frm);
		setTimeout(() => set_procurement_status_indicator(frm), 0);
		frm.fields_dict.supplier_invoices.grid.update_docfield_property("invoice_pdf", "options", {
			method: "erpnext.buying.supplier_invoice_upload.upload_supplier_invoice",
			restrictions: { allowed_file_types: [".pdf", ".xlsx", ".xls", ".png", ".jpg", ".jpeg"] },
			allow_toggle_optimize: false,
			allow_toggle_private: false,
			make_attachments_public: 0,
			allow_web_link: false,
		});
		frm.fields_dict.supplier_invoices.grid.update_docfield_property("supplier", "hidden", 0);
		frm.fields_dict.supplier_invoices.grid.update_docfield_property("supplier", "reqd", 1);
		if (frm.fields_dict.delivery_notes?.grid) {
			frm.fields_dict.delivery_notes.grid.update_docfield_property("delivery_note_file", "options", {
				restrictions: { allowed_file_types: [".pdf", ".zip"] },
				allow_web_link: false,
			});
		}
		set_delivery_notes_editability(frm);
		setup_delivery_note_action(frm);
		set_table_row_number_labels(frm);
		setTimeout(() => set_table_row_number_labels(frm), 100);
		frm.trigger("render_approval_route");
		frm.trigger("render_purchase_orders");
		frm.trigger("render_supplier_contacts");
		if (frm.doc.docstatus !== 1) return;

		frm.add_custom_button(
			__("Purchase Invoice"),
			async () => {
				if (frm.is_dirty()) {
					await frm.save();
				}
				frappe
					.call({
						method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_purchase_invoice_options",
						args: { source_name: frm.doc.name },
					})
					.then((response) => {
						const result = response.message || {};
						const orders = result.eligible_orders || [];
						const missing_suppliers = result.missing_suppliers || [];
						const missing_warning = get_missing_supplier_invoice_warning(missing_suppliers);
						if (!orders.length && missing_suppliers.length) {
							frappe.msgprint({
								title: __("Supplier invoice required"),
								indicator: "orange",
								message: missing_warning,
							});
							return;
						}
						if (!orders.length) {
							frappe.msgprint(__("There are no suppliers with unbilled Purchase Orders."));
							return;
						}

						const suppliers = [...new Map(orders.map((row) => [row.supplier, row])).values()];
						const dialog = new frappe.ui.Dialog({
							title: __("Select Supplier for Purchase Invoice"),
							fields: [
								{
									fieldname: "supplier",
									fieldtype: "Select",
									label: __("Supplier"),
									options: suppliers.map((row) => row.supplier),
									reqd: 1,
									description: `${__(
										"Select the supplier whose invoice you want to record."
									)}<br><span class="procurement-invoice-options">${suppliers
										.map(
											(row) => `<span class="procurement-invoice-option">
												<strong>${frappe.utils.escape_html(row.supplier_name || row.supplier)}</strong>
											<span>${format_currency(row.grand_total, row.currency, 2)} · ${__("Billed")}: ${flt(row.per_billed)}%</span>
											</span>`
										)
										.join("<br>")}</span>`,
								},
								...(missing_suppliers.length
									? [
											{
												fieldname: "missing_supplier_invoice_warning",
												fieldtype: "HTML",
												options: `<div class="alert alert-warning mb-0">${missing_warning}</div>`,
											},
									  ]
									: []),
							],
							primary_action_label: __("Create"),
							primary_action(values) {
								dialog.hide();
								open_supplier_purchase_invoice(frm, values.supplier);
							},
						});
						dialog.show();
					});
			},
			__("Create")
		);
	},

	supplier_invoices_on_form_rendered(frm) {
		render_supplier_invoice_reference(frm, frm.cur_grid);
	},

	refresh_supplier_invoice_links(frm) {
		for (const grid_row of frm.fields_dict.supplier_invoices.grid.grid_rows || []) {
			render_supplier_invoice_reference(frm, grid_row);
		}
	},

	request_initiator_user(frm) {
		frm.trigger("render_procurement_users");
	},

	initiator_user(frm) {
		frm.trigger("render_procurement_users");
	},

	items_already_purchased(frm) {
		frm.trigger("render_procurement_users");
	},

	material_request(frm) {
		frm.trigger("render_procurement_users");
	},

	render_procurement_users(frm) {
		render_procurement_users(frm);
	},

	render_supplier_contacts(frm) {
		render_supplier_contacts(frm);
	},

	workflow_state(frm) {
		frm.trigger("render_approval_route");
		frm.trigger("render_procurement_users");
	},

	procurement_completion_status(frm) {
		set_procurement_status_indicator(frm);
	},

	render_approval_route(frm) {
		const field = frm.get_field("approval_route_html");
		if (!field) return;
		if (frm.is_new()) {
			frm.procurement_route_request = null;
			render_approval_route(frm, field, {});
			const material_requests = get_material_request_names(frm);
			if (!material_requests.length) {
				render_material_request_comments(frm, []);
				return;
			}
			frappe
				.call({
					method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_material_request_summaries",
					args: { material_requests },
				})
				.then((response) => render_material_request_comments(frm, response.message || []));
			return;
		}

		const doc = frm.doc;
		const state = doc.workflow_state;
		const request = frappe
			.call({
				method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_approval_route_summary",
				args: { source_name: doc.name },
			})
			.then((response) => {
				if (
					frm.doc !== doc ||
					doc.workflow_state !== state ||
					frm.procurement_route_request !== request
				) {
					return;
				}
				const route_data = response.message || {};
				render_approval_route(frm, field, route_data);
				render_material_request_comments(frm, route_data.material_requests || []);
				return route_data;
			});
		frm.procurement_route_request = request;
	},

	company(frm) {
		if (!frm.doc.company) return;
		frappe.db.get_value("Company", frm.doc.company, "default_currency").then((response) => {
			frm.set_value("currency", response.message.default_currency);
		});
	},

	set_supplier(frm) {
		set_value_for_all_consolidated_items(frm, "set_supplier", "supplier");
	},

	set_schedule_date(frm) {
		set_value_for_all_consolidated_items(frm, "set_schedule_date", "schedule_date");
	},

	set_warehouse(frm) {
		set_value_for_all_consolidated_items(frm, "set_warehouse", "warehouse");
	},

	render_purchase_orders(frm) {
		const field = frm.get_field("purchase_orders_html");
		if (!field || frm.is_new()) return;
		const source_name = frm.doc.name;
		frappe
			.call({
				method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_purchase_order_summary",
				args: { source_name },
			})
			.then((response) => {
				if (frm.doc.name !== source_name) return;
				const rows = response.message || [];
				if (!rows.length) {
					field.$wrapper.html(
						`<div class="text-muted">${__("Purchase Orders have not been created yet.")}</div>`
					);
					return;
				}
				const body = rows
					.map(
						(row) => `<tr>
						<td><a href="/app/purchase-order/${encodeURIComponent(row.name)}">${frappe.utils.escape_html(
							row.name
						)}</a></td>
						<td>${frappe.utils.escape_html(row.supplier_name || row.supplier)}</td>
						<td class="text-right">${format_currency(row.grand_total, row.currency, 2)}</td>
						<td class="text-right">${flt(row.per_billed)}%</td>
						<td>${render_order_payment_badge(row)}</td>
						<td>${render_payment_instruction_badge(row)}</td>
						<td>${render_percentage_progress(row.per_received)}</td>
					</tr>`
					)
					.join("");
				const receipt_rows = [
					...new Map(
						rows
							.flatMap((row) => row.purchase_receipts || [])
							.map((receipt) => [
								`${receipt.name}::${receipt.purchase_order}::${receipt.warehouse || ""}`,
								receipt,
							])
					).values(),
				];
				field.$wrapper
					.html(`<div class="procurement-created-tables"><div class="table-responsive"><table class="table table-bordered table-sm">
				<thead><tr><th>${__("Purchase Order")}</th><th>${__("Supplier")}</th><th class="text-right">${__(
					"Grand Total"
				)}</th><th class="text-right">${__("Billed")}</th><th>${__("Payment Completed")}</th><th>${__(
					"Payment Instruction"
				)}</th><th>${__("Received")}</th></tr></thead><tbody>${body}</tbody></table></div>
				<h5 class="mt-4 mb-3">${__("Purchase Receipts")}</h5>
				${render_purchase_receipt_table(receipt_rows)}</div>
				${render_created_document_cards(rows, receipt_rows)}`);
			});
	},
});

function append_item_like_column(row) {
	return $("<div class='col grid-static-col cpo-item-like-column'></div>")
		.attr(
			"style",
			"flex:0 0 32px;max-width:32px;display:flex;align-items:center;justify-content:center;padding:0!important;"
		)
		.appendTo(row);
}

function render_item_like_header(frm) {
	const header = frm.fields_dict.items?.grid?.header_row;
	const row = header?.row;
	header?.configure_columns_button?.css({
		display: "flex",
		alignItems: "center",
		justifyContent: "center",
	});
	if (!row || row.children(".cpo-item-like-column").length) return;
	append_item_like_column(row)
		.attr("title", __("Liked"))
		.append("<i class='fa fa-heart-o' aria-hidden='true'></i>");
}

function render_item_like(frm, grid_row) {
	const row = grid_row.doc;
	render_item_like_header(frm);
	grid_row.open_form_button?.parent().css({
		display: "flex",
		alignItems: "center",
		justifyContent: "center",
	});
	grid_row.row.children(".cpo-item-like-column").remove();
	grid_row.row.find(".cpo-item-like").remove();
	const cell = append_item_like_column(grid_row.row);
	const liked = cint(row.custom_item_liked) === 1;
	const button = $("<button type='button' class='btn btn-link btn-xs cpo-item-like'></button>")
		.attr({ "aria-label": liked ? __("Unlike") : __("Like"), "aria-pressed": String(liked) })
		.attr("title", liked ? __("Unlike") : __("Like"))
		.css({ color: liked ? "var(--cpo-item-like-active, #000)" : "var(--text-color)", padding: "0 6px" })
		.append($("<i aria-hidden='true'></i>").addClass(liked ? "fa fa-heart" : "fa fa-heart-o"))
		.prop("disabled", !frm.perm.some((perm) => perm.write))
		.appendTo(cell);
	button.on("click", async (event) => {
		event.preventDefault();
		event.stopImmediatePropagation();
		button.prop("disabled", true);
		try {
			if (frm.is_new() || row.__islocal) {
				await frappe.model.set_value(row.doctype, row.name, "custom_item_liked", liked ? 0 : 1);
			} else {
				const response = await frappe.call({
					method: "erpnext.buying.procurement_item_likes.set_item_like",
					args: { order_name: frm.doc.name, item_name: row.name, liked: !liked },
				});
				row.custom_item_liked = response.message;
			}
		} finally {
			render_item_like(frm, grid_row);
		}
	});
}

function get_missing_supplier_invoice_warning(suppliers) {
	const supplier_names = suppliers
		.map((row) => frappe.utils.escape_html(row.supplier_name || row.supplier))
		.join(", ");
	return __(
		"Supplier invoices are missing for: {0}. Attach at least one supplier invoice before creating a Purchase Invoice for these suppliers.",
		[supplier_names]
	);
}

function render_approval_route(frm, field, route_data) {
	const invoice_count = cint(route_data.payment_invoice_count ?? frm.doc.payment_invoice_count);
	const receipt_count = cint(route_data.payment_receipt_count ?? frm.doc.payment_receipt_count);
	const created_invoice_count = cint(
		route_data.created_invoice_count ?? route_data.submitted_invoice_count
	);
	const has_submitted_invoice = created_invoice_count > 0;
	const all_invoices_created = invoice_count > 0 && created_invoice_count >= invoice_count;
	const external_payment = Boolean(route_data.external_payment);
	const payment_complete = external_payment || (has_submitted_invoice && receipt_count >= invoice_count);
	const warehouse_receipt_complete = Boolean(route_data.warehouse_receipt_complete);
	const purchase_receipt_complete = Boolean(route_data.purchase_receipt_complete);
	const missing_delivery_note_suppliers = route_data.missing_delivery_note_suppliers || [];
	const final_approval_count = cint(route_data.final_approval_count);
	const final_approval_required = cint(route_data.final_approval_required);
	const final_approval_automatic = Boolean(route_data.final_approval_automatic);
	const stages = [
		{ key: "preparation", title: __("Preparation"), role: __("Buyer"), icon: "edit" },
		{
			key: "department_review",
			title: __("Department Review"),
			role: __("Department Head"),
			icon: "review",
		},
		{
			key: "final_approval",
			title: __("Final Approval"),
			role: __("Final Approver"),
			icon: "check",
		},
		{ key: "posting", title: __("Posting"), role: __("Buyer"), icon: "clipboard" },
		{
			key: "payment",
			title: __("Payment"),
			role: __("Treasurer"),
			icon: "es-line-payments",
		},
		{
			key: "receipt",
			title: __("Goods Receipt"),
			role: __("Warehouse Manager"),
			icon: "clipboard",
		},
	];
	const state = frm.doc.workflow_state || "Чернетка";
	const state_indexes = {
		Чернетка: 0,
		"Потребує доопрацювання": 0,
		"Перевірка підрозділу": 1,
		"Фінальне погодження": 2,
		Погоджено: 3,
		Проведено: 3,
	};
	const current_index = state_indexes[state] ?? 0;
	const is_rework = state === "Потребує доопрацювання";
	const is_rejected = state === "Відхилено";
	const state_class = is_rejected ? "is-rejected" : is_rework ? "is-rework" : "";

	const steps = stages
		.map((stage, index) => {
			const is_payment = stage.key === "payment";
			const is_receipt = stage.key === "receipt";
			const is_posting = stage.key === "posting";
			const is_final_approval = stage.key === "final_approval";
			const completed = is_receipt
				? purchase_receipt_complete
				: is_payment
				? payment_complete
				: !is_rejected &&
				  (index < current_index || (is_posting && frm.doc.docstatus === 1 && all_invoices_created));
			const current = is_receipt
				? payment_complete && !purchase_receipt_complete
				: is_payment
				? frm.doc.docstatus === 1 && has_submitted_invoice && !payment_complete
				: !is_rejected &&
				  ((frm.doc.docstatus !== 1 && index === current_index) ||
						(is_posting && frm.doc.docstatus === 1 && !all_invoices_created));
			const status_class = completed ? "is-complete" : current ? "is-current" : "is-pending";
			const actors = is_receipt
				? route_data.receipt_actors || []
				: is_payment
				? external_payment && route_data.external_payer
					? [route_data.external_payer]
					: route_data.payment_actors || []
				: is_final_approval && (route_data.final_approved_users || []).length
				? route_data.final_approved_users
				: route_data.stage_actors?.[stage.key]
				? [route_data.stage_actors[stage.key]]
				: current
				? route_data.current_assignees || []
				: [];
			let actor_text = get_route_actor_text(actors, completed, current);
			let role_text = stage.role;
			if (is_final_approval && final_approval_automatic && completed) {
				role_text = __("Approved automatically");
				actor_text = "";
			} else if (is_final_approval && route_data.final_approval_department_head) {
				role_text = __("Approved by Department Head on behalf of all CEOs");
			} else if (is_final_approval && route_data.final_approval_administrator) {
				role_text = __("Approved by Administrator");
			} else if (is_final_approval && (current || completed)) {
				role_text = `${stage.role} · ${final_approval_count}/${final_approval_required}`;
			} else if (is_posting && frm.doc.docstatus === 1 && !all_invoices_created) {
				role_text = `${stage.role} · ${created_invoice_count}/${invoice_count} ${__(
					"invoices created"
				)}`;
			} else if (is_payment && external_payment) {
				role_text = __("Payment was made at the expense of:");
			} else if (is_payment && has_submitted_invoice) {
				role_text = `${stage.role} · ${receipt_count}/${invoice_count} ${__("paid")}`;
			} else if (is_receipt && external_payment && completed) {
				role_text = __("Received by initiator:");
			} else if (is_receipt && current) {
				if (!warehouse_receipt_complete && missing_delivery_note_suppliers.length) {
					role_text = `${stage.role} · ${__(
						"Awaiting Purchase Receipt and supplier delivery notes"
					)}`;
				} else if (missing_delivery_note_suppliers.length) {
					role_text = `${stage.role} · ${__(
						"Awaiting supplier delivery notes"
					)}: ${missing_delivery_note_suppliers.join(", ")}`;
				} else {
					role_text = `${stage.role} · ${__("Awaiting Purchase Receipt")}`;
				}
			}
			const actor_html =
				is_payment && external_payment && route_data.external_payer
					? render_user_link(route_data.external_payer)
					: frappe.utils.escape_html(actor_text);
			const description = frappe.utils.escape_html(role_text);
			return `<div class="cpo-route-segment">
				<div class="cpo-route-step ${status_class}" data-procurement-stage="${stage.key}">
					<div class="cpo-route-icon">${frappe.utils.icon(stage.icon, "sm")}</div>
					<div class="cpo-route-copy">
						<div class="cpo-route-title">${frappe.utils.escape_html(stage.title)}</div>
						<div class="cpo-route-role" title="${description}">${description}</div>
						<div class="cpo-route-actor" title="${frappe.utils.escape_html(actor_text)}">${actor_html}</div>
					</div>
				</div>
			</div>`;
		})
		.join("");

	const origin = render_material_request_origin(route_data.material_requests || []);
	field.$wrapper.html(`<style>
		.cpo-route-card{margin:8px 0 18px;padding:14px 16px;border:1px solid var(--border-color);border-radius:var(--border-radius-md);background:var(--card-bg)}
		.cpo-route-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:6px}
		.cpo-route-heading{font-size:var(--text-md);font-weight:600;color:var(--heading-color)}
		.cpo-route-state{max-width:50%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
		.cpo-route-origin{margin-bottom:14px;font-size:var(--text-sm);color:var(--text-muted)}
		.cpo-route-origin a{font-weight:500}
		.cpo-route-scroll{overflow:visible;padding:2px 0 4px}
		.cpo-route{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));align-items:start;gap:14px;width:100%;min-width:0}
		.cpo-route-segment{min-width:0}
		.cpo-route-step{display:flex;align-items:flex-start;gap:9px;width:100%;min-width:0}
		.cpo-route-icon{display:flex;align-items:center;justify-content:center;width:34px;height:34px;flex:0 0 34px;border:1px solid var(--border-color);border-radius:50%;color:var(--text-muted);background:var(--control-bg)}
		.cpo-route-copy{min-width:0;max-width:none}
		.cpo-route-title{font-size:var(--text-sm);font-weight:600;line-height:1.25;color:var(--text-color);white-space:normal}
		.cpo-route-role{margin-top:2px;font-size:var(--text-xs);line-height:1.25;color:var(--text-muted);white-space:normal;overflow-wrap:anywhere}
		.cpo-route-actor{margin-top:4px;overflow:hidden;text-overflow:ellipsis;font-size:var(--text-xs);line-height:1.2;color:var(--text-color);white-space:nowrap}
		.cpo-route-actor a{font-weight:500}
		.cpo-route-step.is-complete .cpo-route-icon{border-color:var(--green-500);background:var(--green-100);color:var(--green-700)}
		.cpo-route-step.is-current .cpo-route-icon{border-color:var(--blue-500);background:var(--blue-100);color:var(--blue-700);box-shadow:0 0 0 3px var(--blue-50)}
		.cpo-route-step.is-pending{opacity:.5}
		.cpo-route-card.is-rework .cpo-route-step.is-current .cpo-route-icon{border-color:var(--orange-500);background:var(--orange-100);color:var(--orange-700);box-shadow:0 0 0 3px var(--orange-50)}
		.cpo-route-card.is-rejected .cpo-route-icon{border-color:var(--red-300);color:var(--red-500)}
		@media(max-width:767px){.cpo-route-card{padding:12px}.cpo-route{grid-template-columns:1fr;gap:14px}}
	</style>
	<div class="cpo-route-card ${state_class}">
		<div class="cpo-route-head">
			<div class="cpo-route-heading">${__("Approval Route")}</div>
			<span class="indicator-pill no-indicator-dot ${get_route_indicator_color(
				state
			)} cpo-route-state">${frappe.utils.escape_html(state)}</span>
		</div>
		${origin}
		<div class="cpo-route-scroll"><div class="cpo-route">${steps}</div></div>
	</div>`);
}

function set_procurement_status_indicator(frm) {
	const status = frm.doc.procurement_completion_status;
	if (!status) return;
	const color = erpnext.buying.get_procurement_status_color(status);
	frm.page.set_indicator(__(status), color);
}

frappe.ui.form.on("Consolidated Purchase Order Item", {
	items_add(frm, cdt, cdn) {
		for (const [parent_field, child_field] of [
			["set_supplier", "supplier"],
			["set_schedule_date", "schedule_date"],
			["set_warehouse", "warehouse"],
		]) {
			if (frm.doc[parent_field]) {
				frappe.model.set_value(cdt, cdn, child_field, frm.doc[parent_field]);
			}
		}
		frm.trigger("render_supplier_contacts");
	},
	items_remove(frm) {
		frm.trigger("render_supplier_contacts");
		frm.trigger("render_procurement_users");
	},
	material_request(frm) {
		frm.trigger("render_procurement_users");
	},
	supplier(frm) {
		frm.trigger("render_supplier_contacts");
	},
	qty(frm, cdt, cdn) {
		calculate_consolidated_item(frm, cdt, cdn);
	},
	rate(frm, cdt, cdn) {
		calculate_consolidated_item(frm, cdt, cdn);
	},
});

function set_value_for_all_consolidated_items(frm, parent_field, child_field) {
	const value = frm.doc[parent_field];
	if (!value) return;
	(frm.doc.items || []).forEach((row) => {
		frappe.model.set_value(row.doctype, row.name, child_field, value);
	});
}

frappe.ui.form.on("Consolidated Purchase Supplier Invoice", {
	supplier(frm, cdt, cdn) {
		render_supplier_invoice_reference(frm, frm.fields_dict.supplier_invoices.grid.get_row(cdn));
	},
	invoice_pdf(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "invoice_document", get_file_name(row.invoice_pdf));
		if (!row.invoice_pdf || row.invoice_pdf.split("?")[0].toLowerCase().endsWith(".pdf")) {
			render_supplier_invoice_reference(frm, frm.fields_dict.supplier_invoices.grid.get_row(cdn));
			return;
		}

		frappe.model.set_value(cdt, cdn, "invoice_pdf", null);
		frappe.msgprint({
			title: __("Unsupported File Format"),
			message: __("The supplier invoice must be a PDF file."),
			indicator: "red",
		});
	},
});

function open_supplier_purchase_invoice(frm, supplier) {
	return frappe.model.open_mapped_doc({
		method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.make_purchase_invoice",
		frm,
		args: { supplier },
	});
}

function render_supplier_invoice_reference(frm, grid_row) {
	const row = grid_row?.doc;
	if (!row) return;
	const { supplier } = row;
	const linked = frm.procurement_invoice_links;
	const loaded = linked?.source_name === frm.doc.name;
	const invoices = loaded
		? linked.invoices.filter((invoice) => invoice.supplier === supplier && cint(invoice.docstatus) !== 2)
		: [];
	const escape = frappe.utils.escape_html;
	let html = '<span class="text-muted">—</span>';
	if (invoices.length) {
		html = invoices
			.map(
				(invoice) =>
					`<a href="${escape(
						frappe.utils.get_form_link("Purchase Invoice", invoice.name)
					)}">${escape(invoice.name)}</a>`
			)
			.join("<br>");
	} else if (
		supplier &&
		row.invoice_pdf &&
		frm.doc.docstatus !== 2 &&
		frappe.model.can_create("Purchase Invoice")
	) {
		const ready = frm.doc.docstatus === 1 && loaded;
		const hint =
			frm.doc.docstatus === 1
				? __("Loading...")
				: __("Submit the consolidated order before creating a Purchase Invoice.");
		html = `<span${
			ready ? "" : ` title="${escape(hint)}"`
		}><button type="button" class="btn btn-default btn-xs procurement-create-purchase-invoice"${
			ready ? "" : " disabled"
		}>${escape(__("Create Purchase Invoice"))}</button></span>`;
	}
	const column = grid_row.columns.purchase_invoice_action?.static_area;
	const expanded = grid_row.grid_form?.fields_dict.purchase_invoice_action?.$wrapper;
	column?.html(html);
	expanded?.html(`<div class="control-label">${escape(__("Purchase Invoice"))}</div>${html}`);
	for (const wrapper of [column, expanded]) {
		wrapper?.find("a").on("click", (event) => event.stopPropagation());
		wrapper?.find(".procurement-create-purchase-invoice").on("click", async (event) => {
			event.stopPropagation();
			const button = $(event.currentTarget).prop("disabled", true);
			try {
				if (frm.is_dirty()) await frm.save();
				await open_supplier_purchase_invoice(frm, supplier);
			} finally {
				button.prop("disabled", false);
			}
		});
	}
}

frappe.ui.form.on("Consolidated Purchase Delivery Note", {
	delivery_note_file(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "delivery_note_document", get_file_name(row.delivery_note_file));
		if (
			!row.delivery_note_file ||
			[".pdf", ".zip"].some((extension) =>
				row.delivery_note_file.split("?")[0].toLowerCase().endsWith(extension)
			)
		) {
			return;
		}

		frappe.model.set_value(cdt, cdn, "delivery_note_file", null);
		frappe.msgprint({
			title: __("Unsupported File Format"),
			message: __("The delivery note must be a PDF or ZIP file."),
			indicator: "red",
		});
	},
});

function get_order_suppliers(frm) {
	const suppliers = (frm.doc.items || []).map((row) => row.supplier).filter(Boolean);
	return [...new Set(suppliers)].length ? [...new Set(suppliers)] : [""];
}

function render_material_request_comments(frm, material_requests) {
	const section = frm.get_field("material_request_comments_section");
	const field = frm.get_field("material_request_comments_html");
	if (!section || !field) return;
	const rows = (material_requests || []).filter((row) => row.procurement_comment);
	frm.set_df_property("material_request_comments_section", "hidden", rows.length ? 0 : 1);
	frm.set_df_property("material_request_comments_html", "hidden", rows.length ? 0 : 1);
	if (!rows.length) {
		field.$wrapper.empty();
		return;
	}

	const content = rows
		.map((row) => {
			const source = `<a href="/app/material-request/${encodeURIComponent(
				row.name
			)}">${frappe.utils.escape_html(row.name)}</a>`;
			return `<div class="cpo-material-request-comment">
				${rows.length > 1 ? `<div class="text-muted small mb-2">${source}</div>` : ""}
				<div class="ql-editor read-mode">${row.procurement_comment}</div>
			</div>`;
		})
		.join("");
	field.$wrapper.html(`<style>
		.cpo-material-request-comment{padding:12px 14px;border:1px solid var(--border-color);border-radius:var(--border-radius-md);background:var(--control-bg);margin-bottom:8px}
		.cpo-material-request-comment .ql-editor{padding:0;min-height:0;color:var(--text-color)}
		.cpo-material-request-comment .ql-editor>:last-child{margin-bottom:0}
	</style>${content}`);
}

function get_material_request_names(frm) {
	const names = (frm.doc.items || []).map((row) => row.material_request).filter(Boolean);
	if (frm.doc.material_request) names.push(frm.doc.material_request);
	return [...new Set(names)];
}

function set_delivery_notes_editability(frm) {
	const can_edit =
		frm.doc.docstatus === 1 &&
		[frm.doc.owner, frm.doc.initiator_user].includes(frappe.session.user) &&
		frappe.user_roles.includes("Закупівельник") &&
		frm.doc.procurement_completion_status !== "Завершено";
	frm.set_df_property("delivery_notes", "read_only", can_edit ? 0 : 1);
}

function get_supplier_pair_query(reference_supplier, target_field) {
	return {
		query: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_related_supplier_options",
		filters: { reference_supplier: reference_supplier || "", target_field },
	};
}

function set_table_row_number_labels(frm) {
	["items", "supplier_invoices", "delivery_notes"].forEach((fieldname) => {
		frm.fields_dict[fieldname]?.grid?.wrapper.find(".grid-heading-row .row-index span").text("\u2116");
	});
}

function render_procurement_users(frm) {
	const doc = frm.doc;
	const initiator = doc.request_initiator_user;
	const buyer = doc.initiator_user || doc.owner;
	const users = [...new Set([initiator, buyer].filter(Boolean))];
	const people = frm.body.find(".procurement-form-header .procurement-form-people");
	const render = (names = {}) => {
		if (
			frm.doc !== doc ||
			initiator !== doc.request_initiator_user ||
			buyer !== (doc.initiator_user || doc.owner)
		)
			return;
		if (people.length) {
			if (people[0].isConnected) render_header_procurement_users(frm, people, buyer, initiator, names);
			return;
		}
		render_user_identity(
			frm,
			"request_initiator_html",
			__("Initiator User"),
			frm.doc.request_initiator_user,
			names[frm.doc.request_initiator_user],
			can_select_request_initiator(frm)
		);
		render_user_identity(
			frm,
			"lead_buyer_html",
			__("Lead Buyer"),
			frm.doc.initiator_user,
			names[frm.doc.initiator_user],
			false
		);
	};

	if (!users.length) {
		render();
		return;
	}
	if (people.length) render();
	frappe
		.call({
			method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_procurement_user_names",
			args: { users },
		})
		.then((response) => render(response.message || {}));
}

function render_header_procurement_users(frm, people, buyer, initiator, names) {
	const identity = (user, role) => {
		const sub = __(role);
		if (!user) return erpnext.entity.html({ name: __("Not specified"), sub, icon: "fa fa-user" });
		const name = names[user] || frappe.user_info(user).fullname;
		const full_name = name && (name !== user || !user.includes("@")) ? name : __("User");
		return erpnext.entity.user({ user, full_name }, { sub });
	};
	people.html(`${identity(buyer, "Lead Buyer")}
		<div class="procurement-header-initiator">${identity(initiator, "Initiator User")}</div>`);
	if (can_select_request_initiator(frm)) {
		$('<button type="button" class="btn btn-xs procurement-initiator-button"></button>')
			.text(__(initiator ? "Change" : "Select"))
			.appendTo(people.find(".procurement-header-initiator"))
			.on("click", () => select_procurement_initiator(frm));
	}
	const details = frm.layout.sections_dict.details_section?.body;
	details?.children(".procurement-prepaid-summary").remove();
	if (details && cint(frm.doc.items_already_purchased)) {
		const note = frappe.utils.escape_html(frm.doc.prepaid_purchase_note || "");
		details.append(`<div class="procurement-prepaid-summary">
			${identity(initiator, "Purchased by")}
			${note ? `<p>${note}</p>` : ""}
		</div>`);
	}
}

function render_user_identity(frm, fieldname, label, user, full_name, editable) {
	const field = frm.get_field(fieldname);
	if (!field) return;
	const display_name = full_name || (user === frappe.session.user ? frappe.session.user_fullname : user);
	const value = display_name
		? `<a href="/app/user/${encodeURIComponent(user)}">${frappe.utils.escape_html(display_name)}</a>`
		: `<span class="text-muted">${__("Not specified")}</span>`;
	const edit_button = editable
		? `<button class="btn btn-xs btn-default ml-2 select-procurement-initiator">${__(
				user ? "Change" : "Select"
		  )}</button>`
		: "";
	field.$wrapper.html(
		`<div class="form-group"><label class="control-label">${frappe.utils.escape_html(
			label
		)}</label><div class="control-value like-disabled-input">${value}${edit_button}</div></div>`
	);
	field.$wrapper.find(".select-procurement-initiator").on("click", () => select_procurement_initiator(frm));
}

function select_procurement_initiator(frm) {
	if (!can_select_request_initiator(frm)) return;
	const dialog = new frappe.ui.Dialog({
		title: __("Select Initiator User"),
		fields: [
			{
				fieldname: "user",
				fieldtype: "Link",
				label: __("User"),
				options: "User",
				reqd: 1,
				description: __("Select the user who requested these materials."),
				get_query: () => ({ filters: { enabled: 1, user_type: "System User" } }),
			},
		],
		primary_action_label: __("Select"),
		primary_action(values) {
			dialog.hide();
			if (can_select_request_initiator(frm)) frm.set_value("request_initiator_user", values.user);
		},
	});
	dialog.$wrapper.addClass("procurement-initiator-dialog");
	dialog.set_value("user", frm.doc.request_initiator_user);
	dialog.show();
}

function can_select_request_initiator(frm) {
	const has_material_request = get_material_request_names(frm).length > 0;
	const editable_state = ["Чернетка", "Потребує доопрацювання"].includes(
		frm.doc.workflow_state || "Чернетка"
	);
	return (
		!has_material_request &&
		frm.doc.docstatus === 0 &&
		editable_state &&
		(frm.is_new() || !frm.doc.owner || frm.doc.owner === frappe.session.user)
	);
}

function render_supplier_contact_link(row) {
	const escape = frappe.utils.escape_html;
	const supplier_url = erpnext.entity.url(["Form", "Supplier", row.supplier]);
	return `<a class="procurement-supplier-link" href="${escape(supplier_url)}">${escape(
		row.supplier_name || row.supplier
	)}</a>`;
}

function render_supplier_contact_card(row) {
	const escape = frappe.utils.escape_html;
	const identity = erpnext.entity.html(
		{
			name:
				row.full_name ||
				row.contact ||
				(row.phone || row.email ? __("Primary Contact") : __("Not specified")),
			key: row.contact || row.supplier,
			image: row.image,
			sub: [row.designation, row.department].filter(Boolean).join(" · "),
			route: row.contact ? ["Form", "Contact", row.contact] : null,
		},
		{ size: 48 }
	);

	let digits = (row.phone || "").replace(/\D/g, "");
	if (/^0\d{9}$/.test(digits)) digits = "38" + digits;
	else if (digits.startsWith("00")) digits = digits.slice(2);
	const has_number = /^[1-9]\d{9,14}$/.test(digits);
	const channels = [
		["Telegram", "paper-plane", `https://t.me/+${digits}`],
		["WhatsApp", "whatsapp", `https://wa.me/${digits}`],
		["Viber", "phone", `viber://chat?number=${encodeURIComponent("+" + digits)}`],
	];
	const buttons = channels
		.map(([name, icon, url]) => {
			const label = `<i class="fa fa-${icon}" aria-hidden="true"></i> ${escape(__(name))}`;
			return has_number
				? `<a class="btn btn-xs btn-default" href="${escape(
						url
				  )}" target="_blank" rel="noopener noreferrer">${label}</a>`
				: `<button class="btn btn-xs btn-default" type="button" disabled>${label}</button>`;
		})
		.join("");
	const phone = row.phone
		? has_number
			? `<a href="tel:+${digits}">${escape(row.phone)}</a>`
			: escape(row.phone)
		: escape(__("Not specified"));
	const email = row.email
		? `<a href="mailto:${escape(row.email)}">${escape(row.email)}</a>`
		: escape(__("Not specified"));

	return `<article class="procurement-supplier-card">
		<div class="procurement-supplier-heading">
			${identity}
			${render_supplier_contact_link(row)}
		</div>
		<div class="procurement-supplier-details">
			<div><div class="text-muted small mb-1">${escape(__("Phone"))}</div>${phone}</div>
			<div><div class="text-muted small mb-1">${escape(__("Email"))}</div>${email}</div>
		</div>
		<div class="procurement-supplier-actions">${buttons}</div>
	</article>`;
}

function render_add_supplier_contact(row) {
	if (!row.can_add_contact) return "";
	const escape = frappe.utils.escape_html;
	return `<button type="button" class="btn btn-xs btn-default procurement-add-supplier-contact"
		data-supplier="${escape(row.supplier)}">
		<i class="fa fa-plus" aria-hidden="true"></i> ${escape(__("Add Contact"))}
	</button>`;
}

function show_add_supplier_contact(frm, row) {
	const doc = frm.doc;
	const dialog = new frappe.ui.Dialog({
		title: __("Add Contact"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p class="procurement-dialog-note">${frappe.utils.escape_html(
					row.supplier_name || row.supplier
				)}</p>`,
			},
			{
				fieldname: "first_name",
				fieldtype: "Data",
				label: __("First Name"),
				reqd: 1,
				description: __("Enter the first name of the supplier's contact person."),
			},
			{ fieldname: "last_name", fieldtype: "Data", label: __("Last Name") },
			{ fieldname: "mobile_no", fieldtype: "Data", label: __("Mobile No"), options: "Phone" },
			{ fieldname: "email_id", fieldtype: "Data", label: __("Email"), options: "Email" },
		],
		primary_action_label: __("Save"),
		async primary_action(values) {
			const button = dialog.get_primary_btn().prop("disabled", true);
			try {
				const response = await frappe.call({
					method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.add_supplier_primary_contact",
					args: { supplier: row.supplier, ...values },
					freeze: true,
				});
				if (!response.message) return;
				dialog.hide();
				if (frm.doc === doc) frm.trigger("render_supplier_contacts");
			} finally {
				button.prop("disabled", false);
			}
		},
	});
	dialog.show();
}

function render_supplier_contacts(frm) {
	const section = frm.get_field("supplier_contacts_section");
	const field = frm.get_field("supplier_contacts_html");
	if (!section || !field) return;
	const suppliers = get_order_suppliers(frm).filter(Boolean);
	const request = Symbol();
	frm._supplier_contacts_request = request;
	const doc = frm.doc;
	frm.set_df_property("supplier_contacts_section", "hidden", suppliers.length ? 0 : 1);
	frm.set_df_property("supplier_contacts_html", "hidden", suppliers.length ? 0 : 1);
	if (!suppliers.length) {
		frm.__supplier_contacts_expanded = false;
		return;
	}

	frappe
		.call({
			method: "erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_supplier_contacts",
			args: frm.is_new() || frm.is_dirty() ? { suppliers } : { source_name: frm.doc.name },
		})
		.then((response) => {
			if (frm.doc !== doc || frm._supplier_contacts_request !== request) return;
			const rows = response.message || [];
			const cards = rows
				.filter((row) => row.has_contact !== false)
				.map(render_supplier_contact_card)
				.join("");
			const without_contact = rows
				.filter((row) => row.has_contact === false)
				.map(
					(row) =>
						`<li>${render_supplier_contact_link(row)}${render_add_supplier_contact(row)}</li>`
				)
				.join("");
			const body = rows
				.map((row) => {
					const email = row.email
						? `<a href="mailto:${frappe.utils.escape_html(row.email)}">${frappe.utils.escape_html(
								row.email
						  )}</a>`
						: `<span class="text-muted">${__("Email is not specified.")}</span>`;
					const phone = row.phone
						? frappe.utils.escape_html(row.phone)
						: `<span class="text-muted">${__("Phone is not specified.")}</span>`;
					const digits = String(row.phone || "").replace(/\D/g, "");
					const viber = digits
						? `<a class="btn btn-xs btn-default" target="_blank" rel="noopener noreferrer" href="viber://chat?number=${encodeURIComponent(
								`+${digits}`
						  )}">${__("Contact via Viber")}</a>`
						: `<button class="btn btn-xs btn-default" disabled>${__(
								"Contact via Viber"
						  )}</button>`;
					const add_contact = render_add_supplier_contact(row);
					const contact_name = row.contact
						? erpnext.entity.html(
								{
									name: row.full_name || row.contact,
									key: row.contact,
									image: row.image,
									route: ["Form", "Contact", row.contact],
								},
								{ size: 22 }
						  )
						: "";
					const contact_detail = add_contact || contact_name;
					return `<tr><td>${frappe.utils.escape_html(row.supplier_name || row.supplier)}${
						contact_detail ? `<div class="mt-2">${contact_detail}</div>` : ""
					}</td><td>${email}</td><td>${phone}</td><td>${viber}</td></tr>`;
				})
				.join("");
			field.$wrapper.html(`<div class="procurement-supplier-cards">${cards}</div>
				${
					without_contact
						? `<section class="procurement-suppliers-without-contact">
							<h5>${__("Without Contact")}</h5><ul>${without_contact}</ul>
						</section>`
						: ""
				}
				<div class="table-responsive procurement-supplier-table"><table class="table table-bordered table-sm">
				<thead><tr><th>${__("Supplier")}</th><th>${__("Email")}</th><th>${__("Phone")}</th><th>${__(
				"Viber"
			)}</th></tr></thead><tbody>${body}</tbody></table></div>`);
			field.$wrapper
				.off("click.procurementSupplierContact")
				.on("click.procurementSupplierContact", ".procurement-add-supplier-contact", (event) => {
					const row = rows.find(
						(supplier) => supplier.supplier === event.currentTarget.dataset.supplier
					);
					if (row?.can_add_contact) show_add_supplier_contact(frm, row);
				});
			const layout_section = (frm.layout?.sections || []).find(
				(row) => row.df.fieldname === "supplier_contacts_section"
			);
			if (!frm.__supplier_contacts_expanded && layout_section) {
				layout_section.collapse(false);
				frm.__supplier_contacts_expanded = true;
			}
		});
}

function get_file_name(file_url) {
	if (!file_url) return null;
	const path = file_url.split("?")[0];
	return decodeURIComponent(path.substring(path.lastIndexOf("/") + 1));
}

function calculate_consolidated_item(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
	frm.set_value(
		"total_qty",
		(frm.doc.items || []).reduce((total, item) => total + flt(item.qty), 0)
	);
	frm.set_value(
		"grand_total",
		(frm.doc.items || []).reduce((total, item) => total + flt(item.amount), 0)
	);
}

function render_status_badge(label, colour) {
	return `<span class="indicator-pill no-indicator-dot ${colour}">${frappe.utils.escape_html(
		label
	)}</span>`;
}

function render_percentage_progress(value) {
	const percentage = Math.max(0, Math.min(100, flt(value)));
	const colour = percentage >= 99.99 ? "var(--green-500)" : "var(--green-400)";
	return `<div class="progress" title="${percentage.toFixed(2)}%" style="height:8px;min-width:90px">
		<div class="progress-bar" role="progressbar" style="width:${percentage}%;background:${colour}"></div>
	</div>`;
}

function render_order_payment_badge(row) {
	return render_status_badge(
		row.payment_complete ? __("Payment completed") : __("Payment not completed"),
		row.payment_complete ? "green" : "gray"
	);
}

function render_payment_instruction_badge(row) {
	return render_status_badge(
		row.fiscal_receipt_added ? __("Added") : __("Payment instruction missing"),
		row.fiscal_receipt_added ? "green" : "gray"
	);
}

function render_created_document_cards(orders, receipts) {
	const escape = frappe.utils.escape_html;
	const supplier_names = new Map(orders.map((row) => [row.name, row.supplier_name || row.supplier]));
	const card = (doctype, name, supplier_name, fields) => `<article class="procurement-created-card">
		<header class="procurement-created-card-heading">
			${supplier_name ? `<h6 class="procurement-created-card-title">${escape(supplier_name)}</h6>` : ""}
			<a class="procurement-created-card-link" href="${escape(frappe.utils.get_form_link(doctype, name))}">${escape(
		name
	)}</a>
		</header>
		<dl>${fields
			.map(([label, value]) => `<div><dt>${escape(__(label))}</dt><dd>${value}</dd></div>`)
			.join("")}</dl>
	</article>`;
	const order_cards = orders.map((row) =>
		card("Purchase Order", row.name, supplier_names.get(row.name), [
			["Grand Total", format_currency(row.grand_total, row.currency, 2)],
			["Billed", `${flt(row.per_billed)}%`],
			["Received", `${Math.max(0, Math.min(100, flt(row.per_received)))}%`],
			["Payment Completed", render_order_payment_badge(row)],
			["Payment Instruction", render_payment_instruction_badge(row)],
		])
	);
	const receipt_cards = receipts.map((row) =>
		card("Purchase Receipt", row.name, supplier_names.get(row.purchase_order), [
			[
				"Purchase Order",
				`<a href="${escape(
					frappe.utils.get_form_link("Purchase Order", row.purchase_order)
				)}">${escape(row.purchase_order)}</a>`,
			],
			["Target Warehouse", escape(row.warehouse || "")],
			["Status", render_purchase_receipt_status(row)],
		])
	);
	return `<div class="procurement-created-cards">
		<h5>${__("Purchase Orders")}</h5>
		<div class="procurement-created-grid">${order_cards.join("")}</div>
		<h5>${__("Purchase Receipts")}</h5>
		${
			receipt_cards.length
				? `<div class="procurement-created-grid">${receipt_cards.join("")}</div>`
				: `<div class="text-muted">${__("Purchase Receipts have not been created yet.")}</div>`
		}
	</div>`;
}

function render_purchase_receipt_status(receipt) {
	return render_status_badge(
		__(receipt.status || "Draft"),
		cint(receipt.docstatus) === 1 ? "green" : "orange"
	);
}

function render_purchase_receipt_table(receipts) {
	if (!receipts.length) {
		return `<div class="text-muted">${__("Purchase Receipts have not been created yet.")}</div>`;
	}
	const body = receipts
		.map((receipt) => {
			const receipt_link = `<a href="/app/purchase-receipt/${encodeURIComponent(
				receipt.name
			)}">${frappe.utils.escape_html(receipt.name)}</a>`;
			const order_link = `<a href="/app/purchase-order/${encodeURIComponent(
				receipt.purchase_order
			)}">${frappe.utils.escape_html(receipt.purchase_order)}</a>`;
			return `<tr><td>${receipt_link}</td><td>${order_link}</td><td>${frappe.utils.escape_html(
				receipt.warehouse || ""
			)}</td><td>${render_purchase_receipt_status(receipt)}</td></tr>`;
		})
		.join("");
	return `<div class="table-responsive"><table class="table table-bordered table-sm">
		<thead><tr><th>${__("Name")}</th><th>${__("Purchase Order")}</th><th>${__("Target Warehouse")}</th><th>${__(
		"Status"
	)}</th></tr></thead><tbody>${body}</tbody></table></div>`;
}

function get_route_indicator_color(state) {
	if (state === "Проведено" || state === "Погоджено") return "green";
	if (state === "Відхилено") return "red";
	if (state === "Потребує доопрацювання") return "orange";
	if (state === "Перевірка підрозділу" || state === "Фінальне погодження") return "yellow";
	return "blue";
}

function render_material_request_origin(material_requests) {
	if (!material_requests.length) {
		return `<div class="cpo-route-origin">${__("Source Material Request is not specified.")}</div>`;
	}

	const requests = material_requests
		.map((request) => {
			const link = `<a href="/app/material-request/${encodeURIComponent(
				request.name
			)}">${frappe.utils.escape_html(request.name)}</a>`;
			const creator = frappe.utils.escape_html(request.created_by?.full_name || request.owner || "");
			return `${link} · ${__("Created by")}: ${creator}`;
		})
		.join("; ");
	return `<div class="cpo-route-origin"><span class="indicator-pill no-indicator-dot purple"><strong>${__(
		"Source Material Request"
	)}</strong></span> ${requests}</div>`;
}

function get_route_actor_text(actors, completed, current) {
	const names = actors.map((actor) => actor.full_name || actor.user).filter(Boolean);
	if (names.length) {
		return names.join(", ");
	}
	if (current) return __("In progress");
	if (completed) return __("User is not recorded");
	return __("Not completed yet");
}

function render_user_link(user) {
	const user_id = user.user || "";
	const label = user.full_name || user_id;
	return `<a href="/app/user/${encodeURIComponent(user_id)}">${frappe.utils.escape_html(label)}</a>`;
}

function setup_delivery_note_action(frm) {
	const section = (frm.layout?.sections || []).find((row) => row.df.fieldname === "delivery_notes_section");
	if (
		(frm.doc.delivery_notes || []).some((row) => row.delivery_note_file) &&
		frm.__expanded_delivery_notes !== frm.doc.name
	) {
		section?.collapse(false);
		frm.__expanded_delivery_notes = frm.doc.name;
	}
	const roles = frappe.user_roles || [];
	const allowed =
		frappe.session.user === "Administrator" ||
		roles.includes("Payments: Казначей") ||
		roles.includes("Закупівельник");
	if (!allowed || frm.doc.docstatus !== 1 || frm.doc.procurement_completion_status === "Завершено") return;
	frm.add_custom_button(__("Attach delivery note"), () => {
		const dialog = new frappe.ui.Dialog({
			title: __("Attach delivery note"),
			fields: [
				{
					fieldname: "supplier",
					fieldtype: "Link",
					options: "Supplier",
					label: __("Supplier"),
					reqd: 1,
					description: __("Select the supplier that issued the delivery note."),
					get_query: () => ({ filters: { name: ["in", get_order_suppliers(frm)] } }),
				},
				{
					fieldname: "file_url",
					fieldtype: "Attach",
					label: __("Supplier Delivery Notes"),
					reqd: 1,
					description: __("Attach the supplier's delivery note as a PDF or ZIP file."),
					options: {
						restrictions: { allowed_file_types: [".pdf", ".zip"] },
						allow_web_link: false,
					},
				},
			],
			primary_action_label: __("Attach"),
			primary_action: async (values) => {
				await frappe.call({
					method: "erpnext.buying.procurement_document_details.add_delivery_note",
					args: { name: frm.doc.name, ...values },
					freeze: true,
				});
				dialog.hide();
				frm.__expanded_delivery_notes = null;
				await frm.reload_doc();
			},
		});
		dialog.show();
	});
}
