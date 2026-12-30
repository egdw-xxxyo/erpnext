(() => {
	if (erpnext.selling.mount_bpak_variant_picker) return;
	const { api, request_api, template_filters, value_control, display_value, read_component_snapshot } =
		erpnext.sales_item_variants;
	const pickers = new WeakMap();
	const component_codes = new WeakMap();
	const bpak_api = "erpnext.stock.doctype.bpak.bpak_plan";

	function button(parent, label, action) {
		return $('<button type="button" class="btn btn-default btn-sm">')
			.text(label)
			.on("click", action)
			.appendTo(parent);
	}

	function saved_selection(doc) {
		const raw = doc.variant_selection;
		return raw && frappe.utils.is_json(raw) ? JSON.parse(raw) || {} : {};
	}

	class VariantPicker {
		constructor(frm, wrapper, selected_wrapper, update_dialog, packing) {
			this.frm = frm;
			this.doc = frm.doc;
			this.update_dialog = update_dialog;
			this.packing = packing;
			this.dialog_selections = update_dialog
				? (this.doc.selected_variants || []).map((row) => ({ ...row }))
				: null;
			this.selection = packing ? {} : saved_selection(this.doc);
			this.attributes = [];
			this.item_buttons = new Map();
			this.selected_prices = new Map();
			this.assembly_materials = {};
			this.component_panels = new Map();
			this.adding = new Set();
			this.editable =
				packing?.editable ??
				(!Number(this.doc.docstatus) && frm.has_perm(frm.is_new() ? "create" : "write"));
			this.search_number = 0;
			this.root = $('<section class="sales-order-variant-picker">').appendTo(wrapper.empty());
			if (this.editable || update_dialog) this.render_picker();
			this.selected = $(
				'<section class="sales-item-variant-results sales-order-variant-matches sales-order-selected-variants">'
			).appendTo(selected_wrapper.empty());
			this.render_selected();
			if (!packing && !update_dialog && !frm.is_new()) {
				this.load_requests();
				if (this.doc.selected_variants?.some((row) => row.component_snapshot))
					this.load_assembly_materials();
			}
		}

		get current() {
			return this.frm.doc === this.doc && this.root[0].isConnected;
		}

		render_picker() {
			const link = frappe.ui.form.make_control({
				df: {
					fieldtype: "Link",
					fieldname: "sales_search_template",
					label: __("Template for Search"),
					options: "Item",
					get_query: () => ({ filters: template_filters }),
					change: () => this.select_template(link.get_value()),
				},
				parent: $('<div class="sales-order-variant-template">').appendTo(this.root),
				render_input: true,
			});
			const search = $('<section class="sales-order-variant-search">').appendTo(this.root);
			const search_header = $('<div class="sales-order-variant-heading">').appendTo(search);
			$("<h5>").text(__("Search by Attributes")).appendTo(search_header);
			button(search_header, __("Add Parameter"), () => this.add_parameter()).prepend(
				frappe.utils.icon("plus", "sm")
			);
			this.filters = $('<div class="sales-order-variant-filters">').appendTo(search);
			this.results = $(
				'<section class="sales-item-variant-results sales-order-variant-matches">'
			).appendTo(this.root);
			$("<h5>").text(__("Item Selection Results")).appendTo(this.results);
			this.status = $('<div class="sales-order-variant-status text-muted" role="status">').appendTo(
				this.results
			);
			this.viewport = $('<div class="sales-order-variant-scroll" tabindex="0">')
				.attr("aria-label", __("Item Selection Results"))
				.hide()
				.appendTo(this.results);
			this.cards = $('<div class="sales-order-variant-cards">').appendTo(this.viewport);
			const footer = $('<footer class="sales-order-variant-heading">').appendTo(this.results);
			this.more = button(footer, __("Load more"), () => this.search({ append: true })).hide();
			if (!this.update_dialog && frappe.model.can_create("Production Request")) {
				button(footer, __("Create Production Request"), () =>
					this.create_request(this.selection.values || {})
				).addClass("ml-auto");
			}
			this.viewport.on("scroll", () => {
				const { scrollTop, clientHeight, scrollHeight } = this.viewport[0];
				if (!this.load_failed && scrollHeight - scrollTop - clientHeight < 100) {
					this.search({ append: true });
				}
			});
			link.set_value(this.selection.template || "");
			if (!this.update_dialog) this.search({ render_filters: true });
		}

		async select_template(template) {
			if (!this.current || template === (this.selection.template || "")) return;
			const extra_attributes = this.selection.extra_attributes || [];
			const values = this.selection.values || {};
			this.selection = {
				template,
				extra_attributes,
				values: Object.fromEntries(
					extra_attributes.filter((name) => name in values).map((name) => [name, values[name]])
				),
			};
			this.attributes = [];
			this.filters.empty();
			const saved = this.save_selection();
			await this.search({ render_filters: true });
			await saved;
		}

		save_selection() {
			if (this.packing || this.update_dialog) return;
			return this.frm.set_value("variant_selection", JSON.stringify(this.selection));
		}

		add_parameter() {
			const dialog = new frappe.ui.Dialog({
				title: __("Add Parameter"),
				fields: [
					{
						fieldname: "attribute",
						fieldtype: "Link",
						label: __("Attribute"),
						options: "Item Attribute",
						reqd: 1,
						get_query: () => {
							const chosen = [
								...this.attributes.map(({ attribute }) => attribute),
								...(this.selection.extra_attributes || []),
							];
							return {
								filters: chosen.length
									? { disabled: 0, name: ["not in", chosen] }
									: { disabled: 0 },
							};
						},
					},
				],
				primary_action_label: __("Add"),
				primary_action: async ({ attribute }) => {
					if (!this.current) return;
					this.selection.extra_attributes = [
						...new Set([...(this.selection.extra_attributes || []), attribute]),
					];
					dialog.hide();
					const saved = this.save_selection();
					await this.search({ render_filters: true });
					await saved;
				},
			});
			erpnext.utils.show_single_use_dialog(dialog);
		}

		async search({ append = false, render_filters = false } = {}) {
			if (!this.current || !this.viewport || (append && (this.loading || this.next_start == null)))
				return;
			if (render_filters) this.filters_stale = true;
			const start = append ? this.next_start : 0;
			const number = ++this.search_number;
			const { template, values, extra_attributes = [] } = this.selection;
			this.loading = false;
			this.load_failed = false;
			this.status.empty();
			if (!append) {
				this.next_start = null;
				this.item_buttons.clear();
				this.cards.empty();
				this.viewport.scrollTop(0).hide();
				this.more.hide();
			}
			if (!template && !extra_attributes.length) {
				this.render_filters([]);
				this.status.text(__("Choose a template or add a parameter to start searching."));
				return;
			}
			this.loading = true;
			if (!append) this.status.text(__("Loading..."));
			this.more.prop("disabled", true);
			try {
				const data = await frappe.xcall(
					this.packing ? `${bpak_api}.find_packing_variants` : `${api}.find_variants`,
					{
						template: template || null,
						values,
						extra_attributes,
						start,
						...(this.packing
							? { bpak: this.packing.name }
							: {
									sales_order: this.frm.is_new() ? null : this.doc.name,
									price_list: this.doc.selling_price_list,
									transaction_date: this.doc.transaction_date,
							  }),
					},
					"POST",
					{ silent: true }
				);
				if (!this.current || number !== this.search_number) return;
				if (this.filters_stale) this.render_filters(data.attributes);
				this.next_start = data.next_start;
				this.render_results(data, append);
			} catch {
				if (!this.current || number !== this.search_number) return;
				this.load_failed = true;
				this.status.text(append ? __("Could not load more items.") : __("Could not find items."));
				if (!append) button(this.status, __("Retry"), () => this.search({ render_filters }));
			} finally {
				if (this.current && number === this.search_number) {
					this.loading = false;
					this.more.prop("disabled", false).toggle(this.next_start != null);
				}
			}
		}

		render_filters(attributes) {
			this.filters_stale = false;
			this.attributes = attributes;
			this.filters.empty();
			for (const attribute of attributes) {
				const field = $('<div class="sales-item-variant-field">').appendTo(this.filters);
				const label = $('<div class="control-label sales-order-variant-label">').appendTo(field);
				$("<span>").text(__(attribute.label)).appendTo(label);
				if (this.selection.extra_attributes?.includes(attribute.attribute)) {
					$('<button type="button" class="btn btn-default btn-xs">')
						.attr("aria-label", __("Remove {0}", [__(attribute.label)]))
						.append(frappe.utils.icon("x", "xs"))
						.on("click", async () => {
							this.selection.extra_attributes = this.selection.extra_attributes.filter(
								(name) => name !== attribute.attribute
							);
							delete this.selection.values?.[attribute.attribute];
							field.remove();
							const saved = this.save_selection();
							await this.search({ render_filters: true });
							await saved;
						})
						.appendTo(label);
				}
				value_control(
					$('<div class="control-input">').appendTo(field),
					attribute,
					this.selection.values?.[attribute.attribute] ?? "",
					async (value) => {
						this.selection.values ||= {};
						if (value === "") delete this.selection.values[attribute.attribute];
						else this.selection.values[attribute.attribute] = value;
						const saved = this.save_selection();
						await this.search();
						await saved;
					}
				);
			}
		}

		render_results(data, append) {
			this.status.empty();
			if (!this.selection.template && !Object.keys(data.values).length) {
				this.status.text(__("Set a parameter value to find matching items."));
				return;
			}
			if (!data.items.length && !append) {
				this.status.text(__("No items match this configuration."));
				return;
			}
			for (const item of data.items) {
				if (this.item_buttons.has(item.name)) continue;
				const card = $('<article class="sales-item-variant-card">').appendTo(this.cards);
				const head = $('<div class="sales-item-variant-card-head">').appendTo(card);
				const details = $("<details>").appendTo(head);
				const summary = $("<summary>")
					.text(item.item_name || item.name)
					.appendTo(details);
				$('<span class="sales-order-variant-meta">')
					.text(
						[item.name, item.template_name || item.variant_of, item.item_group]
							.filter(Boolean)
							.join(" · ")
					)
					.appendTo(summary);
				$('<a class="small">')
					.attr("href", frappe.utils.get_form_link("Item", item.name))
					.text(__("Open Item"))
					.appendTo(details);
				const list = $('<dl class="sales-item-variant-fields">').appendTo(details);
				for (const attribute of item.attributes) {
					const entry = $("<div>").appendTo(list);
					$("<dt>").text(__(attribute.label)).appendTo(entry);
					$("<dd>")
						.text(display_value(attribute, attribute.value) || "—")
						.appendTo(entry);
				}
				const actions = $('<div class="sales-order-variant-card-actions">').appendTo(head);
				if (!this.packing) this.render_search_price(actions, item);
				this.item_buttons.set(
					item.name,
					button(actions, __("Select Variant"), () => this.add_item(item)).addClass(
						"d-inline-flex align-items-center"
					)
				);
			}
			this.update_item_buttons();
			this.viewport.show();
		}

		render_search_price(actions, item) {
			const price = $('<div class="sales-order-variant-price">').appendTo(actions);
			if (item.price) {
				$("<small>").text(__("Variant Price List Rate")).appendTo(price);
				$("<strong>")
					.text(format_currency(item.price.amount, item.price.currency, 2))
					.appendTo(price);
				if (item.stock_uom)
					$("<small>")
						.text(`/ ${__(item.stock_uom)}`)
						.appendTo(price);
			} else {
				$("<small>").text(__("Price not set")).appendTo(price);
			}
		}

		update_item_buttons() {
			if (!this.current) return;
			const added_items = new Set(this.item_rows().map((row) => row.item_code));
			for (const [name, control] of this.item_buttons) {
				const added = added_items.has(name);
				control.prop("disabled", added || this.adding.has(name));
				if (control.data("added") === added) continue;
				control.data("added", added).text(added ? __("Added") : __("Select Variant"));
				if (added) control.prepend($(frappe.utils.icon("check", "sm")).addClass("mr-1"));
			}
		}

		item_rows() {
			if (this.packing) return this.packing.selections();
			return [...this.order_rows(), ...this.selections()];
		}

		order_rows() {
			return this.update_dialog?.get_rows() || this.doc.items || [];
		}

		selections() {
			if (!this.update_dialog) return this.doc.selected_variants || [];
			const linked = new Set(this.order_rows().map((row) => row.selected_variant));
			return this.dialog_selections.filter((variant) => linked.has(variant.item_code));
		}

		async add_item(item) {
			if (
				!this.current ||
				this.adding.has(item.name) ||
				this.item_rows().some((row) => row.item_code === item.name)
			)
				return;
			this.adding.add(item.name);
			this.update_item_buttons();
			if (this.packing) {
				try {
					const selection = await frappe.xcall(
						`${bpak_api}.prepare_packing_variant`,
						{ item_code: item.name, bpak: this.packing.name },
						"POST"
					);
					if (this.current) await this.packing.add_variant(selection, item.stock_uom);
				} finally {
					this.adding.delete(item.name);
					this.refresh_selected();
				}
				return;
			}
			frappe.dom.freeze(__("Adding selected variant"));
			const new_rows = [];
			const starter = this.doc.items?.find((row) => row.__islocal && !row.item_code);
			const original = starter && { ...starter };
			try {
				const selection = await frappe.xcall(`${api}.prepare_selected_variant`, {
					item_code: item.name,
					sales_order: this.frm.is_new() ? null : this.doc.name,
				});
				if (!this.current) return;
				const parts = read_component_snapshot(selection.component_snapshot);
				const item_codes = parts.length ? parts.map((part) => part.item_code) : [item.name];
				if (this.update_dialog) {
					if (await this.update_dialog.add_item(selection.item_code, item_codes)) {
						this.dialog_selections = this.dialog_selections.filter(
							(variant) => variant.item_code !== selection.item_code
						);
						this.dialog_selections.push(selection);
					}
					return;
				}

				for (const [index, item_code] of item_codes.entries()) {
					const row = index === 0 && starter ? starter : this.frm.add_child("items");
					if (row !== starter) new_rows.push(row);
					await frappe.model.set_value(row.doctype, row.name, "item_code", item_code);
					if (row.item_code !== item_code) frappe.throw(__("Could not add selected variant."));
					component_codes.set(row, item_code);
					await frappe.model.set_value(row.doctype, row.name, {
						qty: 1,
						selected_variant: item.name,
					});
				}
				this.frm.add_child("selected_variants", selection);
				this.frm.dirty();
				frappe.show_alert({ message: __("Variant added to the selection"), indicator: "green" });
			} catch (error) {
				if (!this.update_dialog && starter) {
					for (const field of Object.keys(starter)) {
						if (!(field in original)) delete starter[field];
					}
					Object.assign(starter, original);
				}
				for (const row of new_rows) {
					frappe.model.clear_doc(row.doctype, row.name);
				}
				if (this.current && !this.update_dialog) await this.frm.cscript.calculate_taxes_and_totals();
				throw error;
			} finally {
				frappe.dom.unfreeze();
				this.adding.delete(item.name);
				if (this.current) {
					if (!this.update_dialog) this.frm.refresh_field("items");
					this.refresh_selected();
				}
			}
		}

		refresh_selected() {
			if (!this.current) return;
			this.update_item_buttons();
			this.render_selected();
		}

		render_selected() {
			if (this.packing) {
				this.packing.render_selected(this.selected, () => this.refresh_selected());
				return;
			}
			const selections = this.selections();
			this.selected.empty().toggle(selections.length > 0);
			this.selected_prices.clear();
			this.component_panels.clear();
			if (!selections.length) return;
			const components_by_variant = new Map();
			for (const row of this.order_rows()) {
				if (!row.selected_variant) continue;
				if (!components_by_variant.has(row.selected_variant))
					components_by_variant.set(row.selected_variant, []);
				components_by_variant.get(row.selected_variant).push(row.item_name || row.item_code);
				if (!component_codes.has(row)) component_codes.set(row, row.item_code);
			}
			$("<h5>").text(__("Selected Variants")).appendTo(this.selected);
			for (const variant of selections) {
				const card = $('<div class="sales-item-variant-card sales-item-variant-card-head">').appendTo(
					this.selected
				);
				const details = $("<details>").appendTo(card);
				$("<summary>")
					.text(variant.item_name || variant.item_code)
					.appendTo(details);
				$('<a class="small">')
					.attr("href", frappe.utils.get_form_link("Item", variant.item_code))
					.text(variant.item_code)
					.appendTo(details);
				if (variant.configuration_summary) {
					$('<p class="small mt-2">')
						.text(variant.configuration_summary)
						.css("white-space", "pre-line")
						.appendTo(details);
				}
				if (!variant.component_snapshot) {
					const components = components_by_variant.get(variant.item_code);
					$('<p class="small text-muted mt-2">')
						.text(components?.length ? components.join(" · ") : __("No linked order items"))
						.appendTo(details);
				}
				const actions = $('<div class="sales-order-variant-card-actions">').appendTo(card);
				this.render_quantity(actions, variant);
				const price = $('<div class="sales-order-variant-price">').appendTo(actions);
				$("<small>")
					.text(
						this.order_rows().some(
							(row) =>
								row.selected_variant === variant.item_code &&
								row.item_code === variant.item_code
						)
							? __("Amount")
							: __("Components Total")
					)
					.appendTo(price);
				this.selected_prices.set(variant.item_code, $("<strong>").appendTo(price));
				if (this.editable || this.update_dialog) {
					const label = __("Remove {0}", [variant.item_name || variant.item_code]);
					$('<button type="button" class="btn btn-default btn-xs sales-order-variant-remove">')
						.attr({ title: label, "aria-label": label })
						.html(frappe.utils.icon("trash-2", "sm"))
						.on("click", () => this.remove_variant(variant))
						.appendTo(actions);
				}
				if (variant.component_snapshot) {
					const panel = $('<section class="sales-order-variant-components">').appendTo(card);
					this.component_panels.set(variant.item_code, panel);
				}
			}
			this.update_selected_prices();
			this.render_components();
		}

		render_quantity(actions, variant) {
			const rows = this.order_rows().filter((row) => row.selected_variant === variant.item_code);
			const qty = int_or_derived_quantity(variant, rows);
			const control = $('<label class="sales-order-variant-quantity">').appendTo(actions);
			$("<small>").text(__("Quantity")).appendTo(control);
			if (!(this.editable || this.update_dialog) || !rows.length) {
				$("<strong>")
					.text(qty === "" ? "—" : format_number(qty, null, Number.isInteger(qty) ? 0 : null))
					.appendTo(control);
				return;
			}
			const input = $('<input class="form-control" type="number" min="1" step="1" required>')
				.val(qty)
				.appendTo(control);
			input.on("change", async () => {
				const value = Number(input.val());
				if (!Number.isInteger(value) || value < 1) {
					input[0].reportValidity();
					input.val(qty);
					return;
				}
				const difference = value - int_or_derived_quantity(variant, rows);
				if (!difference) return;
				const new_quantity = (row) => {
					const factor = variant.configuration_qty ? flt(row.conversion_factor) || 1 : 1;
					return flt(flt(row.qty) + difference / factor, 6);
				};
				if (this.update_dialog) {
					for (const row of rows) row.qty = new_quantity(row);
					if (variant.configuration_qty) variant.configuration_qty = value;
					this.update_dialog.refresh_rows();
				} else {
					frappe.dom.freeze();
					try {
						for (const row of rows)
							await frappe.model.set_value(row.doctype, row.name, "qty", new_quantity(row));
						if (variant.configuration_qty)
							await frappe.model.set_value(
								variant.doctype,
								variant.name,
								"configuration_qty",
								value
							);
					} finally {
						frappe.dom.unfreeze();
					}
					this.frm.refresh_field("items");
				}
				this.refresh_selected();
			});
		}

		async load_assembly_materials() {
			const materials = await frappe.xcall(
				`${api}.get_assembly_materials`,
				{ sales_order: this.doc.name },
				"GET"
			);
			if (!this.current) return;
			this.assembly_materials = materials;
			this.render_components();
		}

		render_components() {
			if (!this.component_panels.size) return;
			for (const variant of this.selections()) {
				const panel = this.component_panels.get(variant.item_code);
				if (!panel) continue;
				$("<h6>").text(__("Assembly Components")).appendTo(panel.empty());
				const quantities = new Map();
				for (const row of this.order_rows()) {
					if (row.selected_variant !== variant.item_code) continue;
					const qty = flt(row.qty) * (flt(row.conversion_factor) || 1);
					quantities.set(row.item_code, (quantities.get(row.item_code) || 0) + qty);
				}
				const parts = new Map(
					read_component_snapshot(variant.component_snapshot).map((part) => [
						part.item_code,
						{
							...part,
							required_qty: quantities.get(part.item_code) ?? quantities.get(variant.item_code),
						},
					])
				);
				for (const part of this.assembly_materials[variant.item_code] || [])
					parts.set(part.item_code, part);
				if (!parts.size) {
					$('<p class="small text-muted mt-2">')
						.text(__("No linked assembly components"))
						.appendTo(panel);
					continue;
				}
				const table = $('<table class="table">').appendTo(
					$('<div class="table-responsive">').appendTo(panel)
				);
				const header = $("<tr>").appendTo($("<thead>").appendTo(table));
				for (const heading of [
					__("Item"),
					__("UOM"),
					__("Required Qty"),
					__("Consumed in Assembly"),
				]) {
					$('<th scope="col">').text(heading).appendTo(header);
				}
				header.children().slice(2).addClass("text-right");
				const body = $("<tbody>").appendTo(table);
				for (const part of parts.values()) {
					const row = $("<tr>").appendTo(body);
					$("<td>")
						.text(part.item_name || part.item_code)
						.appendTo(row);
					$("<td>")
						.text(__(part.stock_uom || ""))
						.appendTo(row);
					for (const value of [part.required_qty, part.consumed_qty]) {
						$('<td class="text-right">')
							.text(
								value == null
									? "—"
									: format_number(value, null, Number.isInteger(value) ? 0 : null)
							)
							.appendTo(row);
					}
				}
			}
		}

		remove_orphaned_selections() {
			if (!this.current || !this.editable) return;
			const line_codes = new Set((this.doc.items || []).map((row) => row.selected_variant));
			for (const row of [...(this.doc.selected_variants || [])]) {
				if (!line_codes.has(row.item_code)) {
					frappe.model.clear_doc(row.doctype, row.name);
				}
			}
		}

		schedule_selected_prices() {
			if (!this.current || !this.selected_prices.size || this.price_refresh_pending) return;
			this.price_refresh_pending = true;
			requestAnimationFrame(() => {
				this.price_refresh_pending = false;
				if (this.current) this.update_selected_prices();
			});
		}

		update_selected_prices() {
			const totals = new Map();
			for (const row of this.order_rows()) {
				if (!this.selected_prices.has(row.selected_variant)) continue;
				const amount = flt(row.amount ?? flt(row.qty) * flt(row.rate));
				totals.set(row.selected_variant, (totals.get(row.selected_variant) || 0) + amount);
			}
			for (const [variant, output] of this.selected_prices) {
				output.text(
					totals.has(variant) ? format_currency(totals.get(variant), this.doc.currency, 2) : "—"
				);
			}
		}

		async remove_variant(variant) {
			if (!this.current || this.adding.size) return;
			if (this.update_dialog) {
				this.update_dialog.remove_variant(variant.item_code);
				this.refresh_selected();
				return;
			}
			for (const row of (this.doc.items || []).filter(
				(row) => row.selected_variant === variant.item_code
			)) {
				frappe.model.clear_doc(row.doctype, row.name);
			}
			frappe.model.clear_doc(variant.doctype, variant.name);
			this.frm.dirty();
			this.frm.refresh_field("items");
			this.refresh_selected();
			await this.frm.cscript.calculate_taxes_and_totals();
		}

		create_request(values) {
			let packing_order;
			if (this.packing) {
				packing_order = this.doc.sales_order;
				if (this.frm.doctype === "Sales Order" && !this.frm.is_new()) packing_order = this.doc.name;
				if (!packing_order) {
					frappe.show_alert({
						message: __(
							"Select a saved draft Sales Order to create a production request from a BpAK."
						),
						indicator: "orange",
					});
					return;
				}
			}
			const template = this.selection.template;
			const fields = [];
			if (!template) {
				fields.unshift({
					fieldname: "template",
					fieldtype: "Link",
					label: __("Item Template"),
					options: "Item",
					reqd: 1,
					get_query: () => ({ filters: template_filters }),
				});
			}
			fields.push({
				fieldname: "description",
				fieldtype: "Small Text",
				label: __("Description"),
				max_height: "78px",
			});
			const dialog = new frappe.ui.Dialog({
				title: __("Create Production Request"),
				fields,
				primary_action_label: __("Create Draft"),
				primary_action: async ({ description, template: request_template }) => {
					if (!this.current) return;
					dialog.disable_primary_action();
					try {
						const args = { template: template || request_template, values, description };
						if (packing_order) {
							args.sales_order = packing_order;
						} else if (this.frm.is_new() || this.frm.is_dirty()) {
							frappe.validated = true;
							await this.frm.script_manager.trigger("validate");
							await this.frm.script_manager.trigger("before_save");
							if (!frappe.validated || !this.current) return;
							args.order_doc = this.doc;
						} else {
							args.sales_order = this.doc.name;
						}
						const result = await frappe.xcall(`${request_api}.create_request`, args);
						dialog.hide();
						if (packing_order) {
							const link = $("<a>")
								.attr({
									href: frappe.utils.get_form_link("Production Request", result.request),
									target: "_blank",
									rel: "noopener",
								})
								.text(result.request);
							const message = new frappe.ui.Dialog({
								title: __("Production Request Created"),
								indicator: "green",
								primary_action_label: __("Close"),
								primary_action: () => message.hide(),
							});
							message.$body.append(link);
							erpnext.utils.show_single_use_dialog(message);
							return;
						}
						if (this.frm.is_new()) frappe.ui.form.remove_old_form_route();
						this.doc.__unsaved = 0;
						await frappe.set_route("Form", "Production Request", result.request);
					} finally {
						dialog.enable_primary_action();
					}
				},
			});
			erpnext.utils.show_single_use_dialog(dialog);
		}

		async load_requests() {
			const requests = await frappe.xcall(
				`${request_api}.get_order_requests`,
				{ sales_order: this.doc.name },
				"GET"
			);
			if (!this.current || !requests.length) return;
			const section = $('<section class="sales-item-variant-results">').appendTo(this.root);
			$("<h5>").text(__("Production Requests")).appendTo(section);
			for (const request of requests) {
				const row = $('<div class="sales-item-variant-card sales-item-variant-card-head">').appendTo(
					section
				);
				$("<a>")
					.attr("href", frappe.utils.get_form_link("Production Request", request.name))
					.text([request.name, request.item_template].filter(Boolean).join(" · "))
					.appendTo(row);
				$('<span class="indicator-pill gray">').text(__(request.status)).appendTo(row);
			}
		}
	}

	function int_or_derived_quantity(variant, rows) {
		return variant.configuration_qty || (rows.length ? Math.min(...rows.map((row) => flt(row.qty))) : "");
	}

	erpnext.selling.mount_bpak_variant_picker = (frm, wrapper, selected, packing) =>
		new VariantPicker(frm, wrapper, selected, null, packing);
	erpnext.selling.refresh_selected_variants = (frm) => pickers.get(frm)?.refresh_selected();

	erpnext.selling.add_update_item_picker = (frm, dialog, add_item) => {
		const table = dialog.get_field("trans_items");
		const details = $('<details class="sales-order-update-item-picker">').insertAfter(table.$wrapper);
		const selected = $('<div class="sales-order-update-variants">').insertBefore(table.$wrapper);
		$("<summary>").text(__("Search by Template")).appendTo(details);
		const wrapper = $("<div>").appendTo(details);
		const refresh_rows = () => table.grid.refresh();
		const picker = new VariantPicker(frm, wrapper, selected, {
			get_rows: () => table.get_value() || [],
			add_item,
			refresh_rows,
			remove_variant(variant) {
				for (let index = table.df.data.length - 1; index >= 0; index--) {
					if (table.df.data[index].selected_variant === variant) table.df.data.splice(index, 1);
				}
				refresh_rows();
			},
		});
		details.on("toggle", () => {
			if (details.prop("open") && !picker.search_number) picker.search({ render_filters: true });
			picker.update_item_buttons();
		});
		table.$wrapper.on("click change", () => requestAnimationFrame(() => picker.refresh_selected()));
	};

	frappe.ui.form.on("Sales Order", {
		setup(frm) {
			$(frm.wrapper).on("grid-row-render.selected-variant-prices", (_event, row) => {
				if (row.grid.df.fieldname === "items") pickers.get(frm)?.schedule_selected_prices();
			});
		},
		refresh(frm) {
			const wrapper = frm.get_field("variant_picker")?.$wrapper;
			const selected_wrapper = frm.get_field("selected_variants_panel")?.$wrapper;
			if (wrapper?.length && selected_wrapper?.length) {
				pickers.set(frm, new VariantPicker(frm, wrapper, selected_wrapper));
			}
		},
		currency(frm) {
			pickers.get(frm)?.schedule_selected_prices();
		},
		selling_price_list(frm) {
			return pickers.get(frm)?.search();
		},
		transaction_date(frm) {
			return pickers.get(frm)?.search();
		},
	});

	function refresh_assembly_quantities(frm, cdt, cdn) {
		const picker = pickers.get(frm);
		if (picker?.current && frappe.get_doc(cdt, cdn)?.selected_variant) picker.render_components();
	}

	frappe.ui.form.on("Sales Order Item", {
		qty: refresh_assembly_quantities,
		conversion_factor: refresh_assembly_quantities,
		items_add(frm) {
			pickers.get(frm)?.refresh_selected();
		},
		items_remove(frm) {
			pickers.get(frm)?.remove_orphaned_selections();
			pickers.get(frm)?.refresh_selected();
		},
		items_delete(frm) {
			pickers.get(frm)?.remove_orphaned_selections();
			pickers.get(frm)?.refresh_selected();
		},
		async item_code(frm, cdt, cdn) {
			const row = frappe.get_doc(cdt, cdn);
			const values = {};
			if (row.configuration_snapshot && !row.production_request) {
				values.configuration_snapshot = "";
				values.configuration_summary = "";
			}
			if (row.selected_variant && row.item_code !== component_codes.get(row))
				values.selected_variant = "";
			if (Object.keys(values).length) await frappe.model.set_value(cdt, cdn, values);
			if (values.selected_variant === "") pickers.get(frm)?.remove_orphaned_selections();
			pickers.get(frm)?.refresh_selected();
		},
	});
})();
