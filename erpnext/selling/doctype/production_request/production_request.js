(() => {
	const api = "erpnext.selling.doctype.production_request.production_request";

	function prompt_action(frm, action) {
		const fields = [
			{
				fieldname: "note",
				fieldtype: "Small Text",
				label: __("Comment"),
				reqd: ["Propose Changes", "Reject Request"].includes(action),
			},
		];
		if (action === "Link Item to Order") {
			fields.unshift({
				fieldname: "item",
				fieldtype: "Link",
				options: "Item",
				label: __("Item"),
				reqd: 1,
				get_query: () => ({
					filters: {
						is_sales_item: 1,
						disabled: 0,
						has_variants: 0,
						variant_of: frm.doc.item_template,
					},
				}),
			});
		}
		const dialog = new frappe.ui.Dialog({
			title: __(action),
			fields,
			primary_action_label: __(action),
			primary_action: async (values) => {
				dialog.disable_primary_action();
				try {
					if (frm.is_dirty()) await frm.save();
					if (frm.is_dirty()) return;
					await frappe.xcall(`${api}.apply_request_action`, {
						name: frm.doc.name,
						action,
						...values,
					});
					dialog.hide();
					await frm.reload_doc();
				} finally {
					dialog.enable_primary_action();
				}
			},
		});
		dialog.show();
	}

	async function open_item_variant(frm) {
		const doc = frm.doc;
		const result = await frappe.xcall(`${api}.prepare_item_variant`, { name: doc.name }, "POST", {
			freeze: true,
		});
		if (frm.doc !== doc) return;
		if (result.existing_item) {
			frappe.show_alert({
				message: __("A variant with these attributes already exists."),
				indicator: "blue",
			});
			await frappe.set_route("Form", "Item", result.existing_item);
		} else {
			await frappe.model.with_doctype("Item");
			if (frm.doc !== doc) return;
			const [variant] = frappe.model.sync(result.variant);
			await frappe.set_route("Form", "Item", variant.name);
		}
	}

	async function render_attributes(frm, editable, reset = false) {
		const { request_api, value_control } = erpnext.sales_item_variants;
		const doc = frm.doc;
		const root = $("<div>").appendTo(frm.get_field("attributes_editor").$wrapper.empty());
		if (!doc.item_template) {
			if (reset) await frm.set_value("request_attributes", []);
			return;
		}
		const template = doc.item_template;
		const rows = reset ? [] : doc.request_attributes || [];
		root.text(__("Loading..."));
		const definitions = await frappe.xcall(
			`${request_api}.get_request_attributes`,
			{ template, request: frm.is_new() ? null : doc.name, extra: rows.map((row) => row.attribute) },
			"POST"
		);
		if (frm.doc !== doc || doc.item_template !== template || !root[0].isConnected) return;
		if (reset || (frm.is_new() && !rows.length)) {
			await frm.set_value(
				"request_attributes",
				definitions
					.filter((attribute) => attribute.in_template)
					.map(({ attribute }) => ({ attribute }))
			);
		}
		root.empty();
		const table = $('<table class="table sales-item-variant-request-table">').appendTo(
			$('<div class="table-responsive">').appendTo(root)
		);
		const heading = $("<tr>").appendTo($("<thead>").appendTo(table));
		for (const title of [__("Attribute"), __("Existing Value"), __("Propose a New Value")]) {
			$('<th scope="col">').text(title).appendTo(heading);
		}
		if (editable) $('<th scope="col">').attr("aria-label", __("Actions")).appendTo(heading);
		const body = $("<tbody>").appendTo(table);
		const lookup = new Map(definitions.map((attribute) => [attribute.attribute, attribute]));
		for (const row of doc.request_attributes || []) {
			const attribute = lookup.get(row.attribute) || { label: row.attribute };
			const entry = $("<tr>").appendTo(body);
			$('<th scope="row">').text(__(attribute.label)).appendTo(entry);
			value_control(
				$("<td>").appendTo(entry),
				attribute,
				row.attribute_value || "",
				(value) => frappe.model.set_value(row.doctype, row.name, "attribute_value", value),
				{ editable: editable && !attribute.disabled, empty_label: __("Select Value") }
			);
			const proposal = $("<td>").appendTo(entry);
			if (editable && !attribute.disabled) {
				$('<input class="form-control">')
					.attr({
						type: attribute.kind === "number" ? "number" : "text",
						step: "any",
						maxlength: 140,
						"aria-label": __("Propose a New Value for {0}", [__(attribute.label)]),
					})
					.val(row.proposed_value || "")
					.on("change", (event) =>
						frappe.model.set_value(
							row.doctype,
							row.name,
							"proposed_value",
							event.currentTarget.value
						)
					)
					.appendTo(proposal);
			} else {
				proposal.text(row.proposed_value || "—");
			}
			if (editable) {
				const actions = $("<td>").appendTo(entry);
				if (!attribute.in_template) {
					$('<button type="button" class="btn btn-default btn-xs">')
						.attr("aria-label", __("Remove {0}", [__(attribute.label)]))
						.text(__("Remove"))
						.on("click", async () => {
							await frm.set_value(
								"request_attributes",
								doc.request_attributes.filter((entry) => entry.name !== row.name)
							);
							await render_attributes(frm, true);
						})
						.appendTo(actions);
				}
			}
		}
		if (editable) {
			$('<button type="button" class="btn btn-default btn-sm production-request-add-attribute">')
				.text(__("Add Attribute"))
				.on("click", () => add_attribute(frm))
				.appendTo(root);
		}
	}

	function add_attribute(frm) {
		const dialog = new frappe.ui.Dialog({
			title: __("Add Attribute"),
			fields: [
				{
					fieldname: "attribute",
					fieldtype: "Link",
					label: __("Attribute"),
					options: "Item Attribute",
					reqd: 1,
					get_query: () => {
						const selected = (frm.doc.request_attributes || []).map((row) => row.attribute);
						const filters = { disabled: 0 };
						if (selected.length) filters.name = ["not in", selected];
						return { filters };
					},
				},
			],
			primary_action_label: __("Add"),
			primary_action: async ({ attribute }) => {
				if (!frm.doc.request_attributes?.some((row) => row.attribute === attribute)) {
					frm.add_child("request_attributes", { attribute });
					frm.dirty();
				}
				dialog.hide();
				await render_attributes(frm, true);
			},
		});
		dialog.show();
	}

	frappe.ui.form.on("Production Request", {
		setup(frm) {
			frm.set_query("sales_order", () => ({ filters: { docstatus: 0 } }));
			frm.set_query("item_template", () => ({ filters: erpnext.sales_item_variants.template_filters }));
		},
		item_template(frm) {
			if (frm.is_new()) return render_attributes(frm, true, true);
		},
		refresh(frm) {
			const editable =
				frm.has_perm(frm.is_new() ? "create" : "write") &&
				(frm.is_new() || frm.doc.__onload?.can_edit_request);
			for (const field of [
				"qty",
				"item_requirements",
				"component_requirements",
				"technical_requirements",
				"production_notes",
			]) {
				frm.set_df_property(field, "read_only", editable ? 0 : 1);
			}
			render_attributes(frm, editable);
			if (!frm.is_new() && frm.has_perm("write")) {
				for (const action of frm.doc.__onload?.request_actions || []) {
					frm.add_custom_button(
						__(action),
						() => prompt_action(frm, action),
						__("Request Actions")
					);
				}
				if (frm.doc.__onload?.can_create_item_variant) {
					frm.add_custom_button(
						__("Create Item Variant"),
						() => open_item_variant(frm),
						__("Create")
					);
				}
			}
			if (!frm.is_new() && frm.doc.sales_order) {
				frm.add_custom_button(__("Open Sales Order"), () =>
					frappe.set_route("Form", "Sales Order", frm.doc.sales_order)
				);
			}
		},
	});
})();
