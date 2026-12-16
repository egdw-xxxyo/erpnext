(() => {
	const order_type = "Consolidated Purchase Order";
	const api = "erpnext.buying.purchase_receipt_parcel";
	const tracking_field = "custom_parcel_tracking_number";
	const recipient_phone = "custom_parcel_recipient_phone";
	const recipient_name = "custom_parcel_recipient_name";
	const phone = erpnext.procurement_recipient_phone;
	const waybill = erpnext.procurement_waybill;
	let delivery_methods;

	function has_source(doc) {
		return (
			doc.custom_consolidated_purchase_order ||
			doc.subcontracting_receipt ||
			doc.inter_company_reference ||
			doc.amended_from ||
			doc.is_return ||
			(doc.items || []).some(
				(row) =>
					row.purchase_order ||
					row.purchase_order_item ||
					row.purchase_invoice ||
					row.purchase_invoice_item ||
					row.material_request ||
					row.material_request_item
			)
		);
	}

	function render_matches(frm, output, orders) {
		const wrapper = output.$wrapper;
		wrapper.empty();
		$('<span class="purchase-receipt-parcel-count indicator-pill gray no-indicator-dot">')
			.text(orders.length)
			.insertBefore(output.section.indicator);
		if (!orders.length) {
			$('<p class="text-muted small m-0">')
				.text(__("No matching consolidated orders"))
				.appendTo(wrapper);
			return;
		}

		const matches = $('<div class="purchase-receipt-parcel-matches" role="region" tabindex="0">')
			.attr("aria-label", __("Matching Purchase Orders"))
			.appendTo(wrapper);
		for (const order of orders) {
			const card = $('<details class="procurement-created-card">').appendTo(matches);
			const summary = $("<summary>").appendTo(card);
			const overview = $('<span class="purchase-receipt-parcel-overview">').appendTo(summary);
			const heading = $('<span class="purchase-receipt-parcel-heading">').appendTo(overview);
			$('<a class="procurement-created-card-title">')
				.attr("href", frappe.utils.get_form_link(order_type, order.name))
				.text(order.name)
				.appendTo(heading);
			$('<span class="text-muted small">').text(order.company).appendTo(heading);
			const people = $('<span class="purchase-receipt-parcel-people">').appendTo(overview);
			for (const [label, value] of [
				[__("Initiator User"), order.initiator],
				[__("Lead Buyer"), order.lead_buyer],
			]) {
				const person = $("<span>").appendTo(people);
				$('<span class="text-muted small">').text(label).appendTo(person);
				$("<strong>")
					.text(value || __("Not specified"))
					.appendTo(person);
			}
			const reasons = [
				order.waybill_match && __("Waybill Match"),
				order.recipient_phone_match && __("Recipient Phone"),
				order.initiator_phone_match && __("Procurement Initiator Phone"),
				order.recipient_name_match && __("Recipient Name"),
				order.item_match && __("Items"),
				order.supplier_match && __("Supplier"),
			].filter(Boolean);
			const reason_row = $('<span class="purchase-receipt-parcel-reasons">').appendTo(overview);
			$("<strong>").text(__("Matched by")).appendTo(reason_row);
			for (const reason of reasons) {
				$('<span class="indicator-pill blue no-indicator-dot">').text(reason).appendTo(reason_row);
			}
			if (!frm.doc.docstatus && !has_source(frm.doc)) {
				$('<button type="button" class="btn btn-default btn-sm purchase-receipt-parcel-select">')
					.text(__("Select Order"))
					.on("click", (event) => {
						event.stopPropagation();
						open_order_dialog(frm, order, $(event.currentTarget));
					})
					.appendTo(summary);
			}
			$('<span class="purchase-receipt-parcel-chevron" aria-hidden="true">')
				.append(frappe.utils.icon("chevron-down", "sm"))
				.appendTo(summary);
			render_items(card, order.items);
		}
	}

	async function open_order_dialog(frm, consolidated_order, button) {
		const doc = frm.doc;
		button.prop("disabled", true);
		let orders;
		try {
			orders = await frappe.xcall(
				`${api}.get_parcel_purchase_orders`,
				{
					consolidated_order: consolidated_order.name,
				},
				"GET"
			);
		} finally {
			button.prop("disabled", false);
		}
		if (frm.doc !== doc || has_source(doc)) return;
		if (!orders.length) {
			frm.parcel_lookup_values = null;
			update_matches(frm);
			frappe.msgprint(
				__("This consolidated order has no available items on a submitted purchase order.")
			);
			return;
		}

		const preferred_orders = orders.filter((order) => order.supplier === doc.supplier);
		const initial_order =
			orders.length === 1 ? orders[0] : preferred_orders.length === 1 ? preferred_orders[0] : null;
		const dialog = new frappe.ui.Dialog({
			title: __("Link received items"),
			size: "large",
			fields: [
				{
					fieldname: "purchase_order",
					fieldtype: "Select",
					label: __("Purchase Order"),
					options: [
						{ value: "", label: "" },
						...orders.map((order) => ({
							value: order.name,
							label: `${order.name} · ${order.supplier} · ${order.company}`,
						})),
					],
					reqd: 1,
					onchange: () => refresh_order_items(),
				},
				{
					fieldname: "received_items",
					fieldtype: "Table",
					label: __("Items"),
					in_place_edit: true,
					cannot_add_rows: true,
					cannot_delete_rows: true,
					fields: [
						{ fieldname: "source", fieldtype: "Data", hidden: 1 },
						{
							fieldname: "item_name",
							fieldtype: "Data",
							label: __("Item"),
							read_only: 1,
							in_list_view: 1,
							columns: 4,
						},
						{
							fieldname: "uom",
							fieldtype: "Data",
							label: __("UOM"),
							read_only: 1,
							in_list_view: 1,
							columns: 2,
						},
						{
							fieldname: "remaining",
							fieldtype: "Float",
							label: __("Outstanding Quantity"),
							read_only: 1,
							in_list_view: 1,
							columns: 2,
						},
						{
							fieldname: "received",
							fieldtype: "Float",
							label: __("Received Quantity"),
							in_list_view: 1,
							columns: 2,
						},
					],
				},
			],
			primary_action_label: __("Link received items"),
			primary_action: (values) => {
				const order = orders.find((record) => record.name === values.purchase_order);
				const quantities = Object.fromEntries(
					(values.received_items || [])
						.filter((row) => flt(row.received))
						.map((row) => [row.source, flt(row.received)])
				);
				if (!Object.keys(quantities).length) {
					frappe.msgprint(__("Enter the quantity actually received for at least one item."));
					return;
				}
				const apply = async () => {
					if (frm.doc !== doc || has_source(doc)) return;
					const primary = dialog.get_primary_btn();
					primary.prop("disabled", true);
					try {
						const receipt = await frappe.xcall(
							`${api}.link_parcel_purchase_order`,
							{
								consolidated_order: consolidated_order.name,
								purchase_order: order.name,
								receipt: doc,
								quantities,
							},
							"POST",
							{ freeze: true }
						);
						if (frm.doc !== doc) return;
						frappe.model.sync(receipt);
						dialog.hide();
						frm.dirty();
						frm.refresh();
					} finally {
						primary.prop("disabled", false);
					}
				};
				if ((doc.supplier && doc.supplier !== order.supplier) || doc.company !== order.company) {
					frappe.confirm(
						__("Use supplier {0} and company {1} from the selected purchase order?", [
							frappe.utils.escape_html(order.supplier),
							frappe.utils.escape_html(order.company),
						]),
						apply
					);
				} else {
					return apply();
				}
			},
		});
		function refresh_order_items() {
			const order = orders.find((record) => record.name === dialog.get_value("purchase_order"));
			const grid = dialog.get_field("received_items").grid;
			const same_item = (a, b) => a.item_code === b.item_code && a.uom === b.uom;
			grid.df.data = (order?.items || []).map((item, idx) => ({
				idx: idx + 1,
				source: item.name,
				item_name: item.item_name || item.item_code,
				uom: item.uom,
				remaining: item.remaining,
				received:
					order.items.filter((row) => same_item(item, row)).length === 1
						? (doc.items || [])
								.filter((row) => same_item(item, row))
								.reduce((qty, row) => qty + flt(row.qty) + flt(row.rejected_qty), 0)
						: 0,
			}));
			grid.refresh();
		}
		dialog.$wrapper.addClass("purchase-receipt-link-dialog");
		dialog.show();
		if (initial_order) await dialog.set_value("purchase_order", initial_order.name);
	}

	function render_items(card, items) {
		const content = $('<div class="purchase-receipt-parcel-items">').appendTo(card);
		if (!items.length) {
			$('<p class="text-muted small m-0">').text(__("No items to display")).appendTo(content);
			return;
		}
		const table = $('<table class="table table-bordered">').appendTo(content);
		const header = $("<tr>").appendTo($("<thead>").appendTo(table));
		for (const label of [__("Item"), __("Quantity"), __("UOM")]) {
			$('<th scope="col">').text(label).appendTo(header);
		}
		const body = $("<tbody>").appendTo(table);
		for (const item of items) {
			const row = $("<tr>").appendTo(body);
			const label = item.item_name || item.item_code;
			const name = $("<td>").text(label).appendTo(row);
			if (item.item_code && item.item_code !== label) {
				$('<small class="d-block text-muted">').text(item.item_code).appendTo(name);
			}
			const quantity =
				item.qty == null ? "" : format_number(item.qty, null, Number.isInteger(item.qty) ? 0 : null);
			$("<td>").text(quantity).appendTo(row);
			$("<td>").text(item.uom).appendTo(row);
		}
	}

	function field_value(frm, fieldname) {
		const control = frm.get_field(fieldname);
		return control.disp_status === "Write" ? control.$input?.val() : frm.doc[fieldname];
	}

	function update_waybill_input(frm) {
		const field = frm.get_field(tracking_field);
		if (!field) return;
		const doc = frm.doc;
		if (!cint(doc.custom_is_parcel)) {
			waybill.configure(field);
			return;
		}
		if (delivery_methods) {
			waybill.configure(field, delivery_methods[doc.custom_parcel_carrier]);
			return;
		}
		waybill.get_methods().then(
			(methods) => {
				delivery_methods = methods;
				if (frm.doc === doc) update_waybill_input(frm);
			},
			() => {}
		);
	}

	function lookup_values(frm) {
		const parcel = cint(frm.doc.custom_is_parcel);
		return {
			delivery_type: parcel ? frm.doc.custom_parcel_carrier || "" : "",
			tracking_number: parcel ? waybill.normalize(field_value(frm, tracking_field)) : "",
			recipient_phone: parcel ? phone.key(field_value(frm, recipient_phone)) || "" : "",
			recipient_name: parcel ? field_value(frm, recipient_name) : "",
			item_codes: [...new Set((frm.doc.items || []).map((row) => row.item_code).filter(Boolean))],
			supplier: frm.doc.supplier || "",
		};
	}

	function show_message(wrapper, message) {
		wrapper.empty().append($('<p class="text-muted small m-0">').text(message));
	}

	function update_matches(frm) {
		const output = frm.get_field("custom_parcel_matches_html");
		if (!output) return;
		const doc = frm.doc;
		const values = lookup_values(frm);
		const show =
			!has_source(doc) &&
			Boolean(cint(doc.custom_is_parcel) || values.item_codes.length || values.supplier);
		frm.toggle_display("custom_parcel_matches_section", show);
		if (!show && !cint(doc.custom_is_parcel)) {
			frm.parcel_lookup_values = null;
			output.$wrapper.empty();
			output.section.head?.children(".purchase-receipt-parcel-count").remove();
			return;
		}

		const key = JSON.stringify([doc.name, show, values]);
		if (frm.parcel_lookup_values === key) return;
		frm.parcel_lookup_values = key;
		output.$wrapper.empty();
		output.section.head?.children(".purchase-receipt-parcel-count").remove();
		frm.schedule_parcel_lookup(doc, values, show, key);
	}

	async function lookup_orders(frm, doc, values, show, key) {
		const output = frm.get_field("custom_parcel_matches_html");
		const wrapper = output.$wrapper;
		const is_current = () => frm.doc === doc && frm.parcel_lookup_values === key;
		try {
			let valid_waybill = false;
			if (cint(doc.custom_is_parcel)) {
				const methods = await waybill.get_methods();
				if (!is_current()) return;
				valid_waybill = waybill.matches(methods[values.delivery_type], values.tracking_number);
			}
			if (!show) return;
			if (!valid_waybill && !values.recipient_phone && !values.item_codes.length && !values.supplier) {
				show_message(wrapper, __("Search by waybill, recipient phone, item or supplier."));
				return;
			}
			const orders = await frappe.xcall(`${api}.find_parcel_orders`, values);
			if (is_current()) render_matches(frm, output, orders);
		} catch {
			if (show && is_current()) show_message(wrapper, __("Could not look up consolidated orders."));
		}
	}

	frappe.ui.form.on("Purchase Receipt", {
		setup(frm) {
			frm.schedule_parcel_lookup = frappe.utils.debounce(
				(doc, values, show, key) => lookup_orders(frm, doc, values, show, key),
				350
			);
			const fields = [tracking_field, recipient_phone, recipient_name];
			const selector = fields.map((name) => `[data-fieldname="${name}"] input`).join(", ");
			$(frm.wrapper).on(
				"focusin.purchase-receipt-parcel",
				`[data-fieldname="${recipient_phone}"] input`,
				() => phone.attach(frm.get_field(recipient_phone))
			);
			$(frm.wrapper).on(
				"focusin.purchase-receipt-parcel",
				`[data-fieldname="${tracking_field}"] input`,
				() => update_waybill_input(frm)
			);
			$(frm.wrapper).on("input.purchase-receipt-parcel", selector, () => update_matches(frm));
		},
		refresh(frm) {
			frm.parcel_lookup_values = null;
			phone.attach(frm.get_field(recipient_phone));
			update_waybill_input(frm);
			update_matches(frm);
		},
		custom_is_parcel(frm) {
			phone.attach(frm.get_field(recipient_phone));
			update_waybill_input(frm);
			update_matches(frm);
		},
		supplier: update_matches,
		custom_parcel_carrier(frm) {
			update_waybill_input(frm);
			update_matches(frm);
		},
		[tracking_field]: update_matches,
		[recipient_phone]: update_matches,
		[recipient_name]: update_matches,
		validate(frm) {
			const value = frm.doc[recipient_phone];
			if (cint(frm.doc.custom_is_parcel) && value && !phone.key(value)) {
				frappe.throw(__(phone.error));
			}
		},
		subcontracting_receipt: update_matches,
		is_return: update_matches,
	});

	frappe.ui.form.on("Purchase Receipt Item", {
		items_remove: update_matches,
		item_code: update_matches,
		purchase_order: update_matches,
		purchase_invoice: update_matches,
		material_request: update_matches,
	});
})();
