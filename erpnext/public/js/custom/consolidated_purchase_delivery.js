(() => {
	const doctype = "Consolidated Purchase Order";
	const api = "erpnext.buying.doctype.consolidated_purchase_order.delivery";
	const phone = erpnext.procurement_recipient_phone;
	const waybill = erpnext.procurement_waybill;

	function can_manage_shipments(frm, permission) {
		return (
			frm.doc.procurement_completion_status !== "Завершено" &&
			(frm.is_new() ? frappe.model.can_create(doctype) : frm.doc.__onload?.[permission])
		);
	}

	function render_deliveries(frm) {
		const field = frm.get_field("delivery_cards_html");
		if (!field) return;
		const wrapper = field.$wrapper.empty();
		if (can_manage_shipments(frm, "can_add_shipment")) {
			const toolbar = $('<div class="cpo-delivery-toolbar">').appendTo(wrapper);
			$('<button type="button" class="btn btn-default btn-sm cpo-add-delivery">')
				.text(__("Add Delivery"))
				.prepend(frappe.utils.icon("plus", "sm"))
				.on("click", (event) => open_dialog(frm, $(event.currentTarget)))
				.appendTo(toolbar);
		}

		const shipments = frm.doc.shipments || [];
		if (!shipments.length) {
			$('<p class="text-muted small m-0">').text(__("No deliveries added")).appendTo(wrapper);
			return;
		}
		const cards = $('<div class="procurement-created-grid cpo-delivery-cards">').appendTo(wrapper);
		const can_remove = can_manage_shipments(frm, "can_remove_shipment");
		for (const shipment of shipments) {
			const card = $('<article class="procurement-created-card">').appendTo(cards);
			const heading = $(
				'<div class="procurement-created-card-heading flex-nowrap align-items-start">'
			).appendTo(card);
			$('<h5 class="procurement-created-card-title">')
				.text(shipment.supplier || __("Not specified"))
				.appendTo(heading);
			if (can_remove) {
				const label = __("Delete Delivery");
				$('<button type="button" class="btn btn-default btn-xs flex-shrink-0">')
					.attr({ title: label, "aria-label": label })
					.html(frappe.utils.icon("trash-2", "sm"))
					.on("click", (event) => confirm_removal(frm, shipment, $(event.currentTarget)))
					.appendTo(heading);
			}
			const facts = [
				[__("Delivery Method"), __(shipment.delivery_type)],
				[__("Delivery Waybill Number"), shipment.tracking_number],
				[__("Recipient Name"), shipment.recipient_name],
				[__("Recipient Phone"), phone.format(shipment.recipient_phone), "cpo-delivery-phone"],
			].filter(([, value]) => value);
			if (!facts.length) continue;
			const details = $("<dl>").appendTo(card);
			for (const [label, value, value_class = ""] of facts) {
				const item = $("<div>").appendTo(details);
				$("<dt>").text(label).appendTo(item);
				$("<dd>").addClass(value_class).text(value).appendTo(item);
			}
		}
	}

	function confirm_removal(frm, shipment, button) {
		const doc = frm.doc;
		frappe.confirm(__("Delete this delivery?"), async () => {
			if (
				frm.doc !== doc ||
				!can_manage_shipments(frm, "can_remove_shipment") ||
				button.prop("disabled")
			)
				return;
			if (frm.is_new()) {
				frappe.model.clear_doc(shipment.doctype, shipment.name);
				frm.dirty();
			} else {
				button.prop("disabled", true);
				try {
					const revision = await frappe.xcall(
						`${api}.remove_shipment`,
						{ name: doc.name, modified: doc.modified, shipment_name: shipment.name },
						"POST",
						{ freeze: true }
					);
					if (frm.doc !== doc) return;
					frappe.model.clear_doc(shipment.doctype, shipment.name);
					doc.modified = revision.modified;
					doc.modified_by = revision.modified_by;
				} finally {
					button.prop("disabled", false);
				}
			}
			render_deliveries(frm);
		});
	}

	async function open_dialog(frm, button) {
		const doc = frm.doc;
		let delivery_methods;
		button.prop("disabled", true);
		try {
			delivery_methods = await waybill.get_methods();
		} finally {
			button.prop("disabled", false);
		}
		if (frm.doc !== doc || !can_manage_shipments(frm, "can_add_shipment")) return;

		const suppliers = [...new Set((doc.items || []).map((row) => row.supplier).filter(Boolean))];
		const dialog = new frappe.ui.Dialog({
			title: __("Add Delivery"),
			fields: [
				{
					fieldname: "supplier",
					fieldtype: "Select",
					label: __("Supplier"),
					options: ["", ...suppliers],
				},
				{
					fieldname: "delivery_type",
					fieldtype: "Select",
					label: __("Delivery Method"),
					options: ["", ...Object.keys(delivery_methods)],
					reqd: 1,
					onchange() {
						const method = delivery_methods[this.get_value()];
						const field = dialog.get_field("tracking_number");
						const required = Boolean(method?.pattern);
						field.df.hidden = Number(!required);
						field.df.reqd = Number(required);
						field.refresh();
						waybill.configure(field, method);
					},
				},
				{
					fieldname: "tracking_number",
					fieldtype: "Data",
					label: __("Delivery Waybill Number"),
					hidden: 1,
				},
				{ fieldname: "recipient_name", fieldtype: "Data", label: __("Recipient Name") },
				{
					fieldname: "recipient_phone",
					fieldtype: "Data",
					label: __("Recipient Phone"),
					options: "Phone",
				},
			],
			primary_action_label: __("Add"),
			primary_action: async (values) => {
				if (frm.doc !== doc || !can_manage_shipments(frm, "can_add_shipment")) return;
				if (values.recipient_phone && !phone.key(values.recipient_phone)) {
					frappe.msgprint(__(phone.error));
					return;
				}
				const method = delivery_methods[values.delivery_type];
				values.tracking_number = method.pattern ? waybill.normalize(values.tracking_number) : "";
				if (method.pattern && !waybill.matches(method, values.tracking_number)) {
					frappe.msgprint(
						__("Invalid waybill number for {0}. Expected format: {1}.", [
							__(values.delivery_type),
							__(method.hint),
						])
					);
					return;
				}
				if (frm.is_new()) {
					frm.add_child("shipments", values);
					frm.dirty();
				} else {
					const primary_button = dialog.get_primary_btn();
					primary_button.prop("disabled", true);
					try {
						const result = await frappe.xcall(
							`${api}.add_shipment`,
							{ name: doc.name, modified: doc.modified, ...values },
							"POST",
							{ freeze: true }
						);
						if (frm.doc === doc) {
							const [shipment] = frappe.model.sync(result.shipment);
							(doc.shipments ||= []).push(shipment);
							doc.modified = result.modified;
							doc.modified_by = result.modified_by;
						}
					} finally {
						primary_button.prop("disabled", false);
					}
				}
				dialog.hide();
				if (frm.doc === doc) render_deliveries(frm);
			},
		});
		dialog.show();
		phone.attach(dialog.get_field("recipient_phone"));
	}

	frappe.ui.form.on(doctype, { refresh: render_deliveries });
})();
