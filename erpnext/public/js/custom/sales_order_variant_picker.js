(() => {
	const { api, request_api, template_filters, value_control, display_value, read_component_snapshot } =
		erpnext.sales_item_variants;
	const pickers = new WeakMap();
	const component_codes = new WeakMap();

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
		constructor(frm, wrapper, selected_wrapper, update_dialog) {
			this.frm = frm;
			this.doc = frm.doc;
			this.update_dialog = update_dialog;
			this.selection = saved_selection(this.doc);
			this.attributes = [];
			this.item_buttons = new Map();
			this.selected_prices = new Map();
			this.assembly_materials = {};
			this.component_panels = new Map();
			this.adding = new Set();
			this.editable = !Number(this.doc.docstatus) && frm.has_perm(frm.is_new() ? "create" : "write");
			this.search_number = 0;
			this.root = $('<section class="sales-order-variant-picker">').appendTo(wrapper.empty());
			if (update_dialog) {
				this.render_picker();
				return;
			}
			if (this.editable) this.render_picker();
			this.selected = $(
				'<section class="sales-item-variant-results sales-order-variant-matches sales-order-selected-variants">'
			).appendTo(selected_wrapper.empty());
			this.render_selected();
			if (!frm.is_new()) {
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
				.appendTo(this.results);
			this.cards = $('<div class="sales-order-variant-cards">').appendTo(this.viewport);
			const footer = $('<footer class="sales-order-variant-heading">').appendTo(this.results);
			this.more = button(footer, __("Load more"), () => this.search({ append: true }));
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
			this.search({ render_filters: true });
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
			if (this.update_dialog) return;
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
			dialog.show();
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
					`${api}.find_variants`,
					{
						template: template || null,
						values,
						extra_attributes,
						start,
						sales_order: this.frm.is_new() ? null : this.doc.name,
						price_list: this.doc.selling_price_list,
						transaction_date: this.doc.transaction_date,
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
			return (
				this.update_dialog?.get_rows() || [
					...(this.doc.items || []),
					...(this.doc.selected_variants || []),
				]
			);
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
			frappe.dom.freeze(__("Adding selected variant"));
			let row;
			let original_values;
			try {
				if (this.update_dialog) {
					await this.update_dialog.add_item(item.name);
					return;
				}
				const selection = await frappe.xcall(`${api}.prepare_selected_variant`, {
					item_code: item.name,
					sales_order: this.frm.is_new() ? null : this.doc.name,
				});
				if (!this.current) return;
				row = this.doc.items?.find((entry) => entry.__islocal && !entry.item_code);
				if (row) {
					original_values = { ...row };
				} else {
					row = this.frm.add_child("items");
				}
				await frappe.model.set_value(row.doctype, row.name, "item_code", item.name);
				if (row.item_code !== item.name) frappe.throw(__("Could not add selected variant."));
				await frappe.model.set_value(row.doctype, row.name, { qty: 1, selected_variant: item.name });
				component_codes.set(row, item.name);
				this.frm.add_child("selected_variants", selection);
				this.frm.dirty();
				frappe.show_alert({ message: __("Variant added to the selection"), indicator: "green" });
			} catch (error) {
				if (original_values) {
					for (const field of Object.keys(row)) {
						if (!(field in original_values)) delete row[field];
					}
					Object.assign(row, original_values);
				} else if (row) {
					frappe.model.clear_doc(row.doctype, row.name);
				}
				if (this.current && row) await this.frm.cscript.calculate_taxes_and_totals();
				throw error;
			} finally {
				frappe.dom.unfreeze();
				this.adding.delete(item.name);
				if (this.current) {
					if (this.update_dialog) {
						this.update_item_buttons();
					} else {
						this.frm.refresh_field("items");
						this.refresh_selected();
					}
				}
			}
		}

		refresh_selected() {
			if (!this.current) return;
			this.update_item_buttons();
			this.render_selected();
		}

		render_selected() {
			const selections = this.doc.selected_variants || [];
			this.selected.empty().toggle(selections.length > 0);
			this.selected_prices.clear();
			this.component_panels.clear();
			if (!selections.length) return;
			const components_by_variant = new Map();
			for (const row of this.doc.items || []) {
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
				const price = $('<div class="sales-order-variant-price">').appendTo(actions);
				$("<small>")
					.text(variant.component_snapshot ? __("Amount") : __("Components Total"))
					.appendTo(price);
				this.selected_prices.set(variant.item_code, $("<strong>").appendTo(price));
				if (this.editable) {
					button(actions, __("Remove"), () => this.remove_variant(variant));
				}
				if (variant.component_snapshot) {
					const panel = $('<section class="sales-order-variant-components">').appendTo(card);
					this.component_panels.set(variant.item_code, panel);
				}
			}
			this.update_selected_prices();
			this.render_components();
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
			const quantities = new Map();
			for (const row of this.doc.items || []) {
				if (!row.selected_variant || row.selected_variant !== row.item_code) continue;
				const qty = flt(row.qty) * (flt(row.conversion_factor) || 1);
				quantities.set(row.item_code, (quantities.get(row.item_code) || 0) + qty);
			}
			for (const variant of this.doc.selected_variants || []) {
				const panel = this.component_panels.get(variant.item_code);
				if (!panel) continue;
				$("<h6>").text(__("Assembly Components")).appendTo(panel.empty());
				const parts = new Map(
					read_component_snapshot(variant.component_snapshot).map((part) => [
						part.item_code,
						{ ...part, required_qty: quantities.get(variant.item_code) },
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
				if (row.component_snapshot && !line_codes.has(row.item_code)) {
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
			for (const row of this.doc.items || []) {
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
			const template = this.selection.template;
			const fields = [
				{ fieldname: "qty", fieldtype: "Float", label: __("Quantity"), default: 1, reqd: 1 },
			];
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
			const dialog = new frappe.ui.Dialog({
				title: __("Create Production Request"),
				fields,
				primary_action_label: __("Create Draft"),
				primary_action: async ({ qty, template: request_template }) => {
					if (!this.current) return;
					dialog.disable_primary_action();
					try {
						const args = { template: template || request_template, values, qty };
						if (this.frm.is_new() || this.frm.is_dirty()) {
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
						if (this.frm.is_new()) frappe.ui.form.remove_old_form_route();
						this.doc.__unsaved = 0;
						await frappe.set_route("Form", "Production Request", result.request);
					} finally {
						dialog.enable_primary_action();
					}
				},
			});
			dialog.show();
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

	erpnext.selling.add_update_item_picker = (frm, dialog, add_item) => {
		const table = dialog.get_field("trans_items");
		const details = $('<details class="sales-order-update-item-picker">').insertBefore(table.$wrapper);
		$("<summary>").text(__("Search by Template")).appendTo(details);
		let picker;
		details.on("toggle", () => {
			if (details.prop("open") && !picker) {
				picker = new VariantPicker(frm, $("<div>").appendTo(details), null, {
					get_rows: () => table.get_value() || [],
					add_item,
				});
			}
			picker?.update_item_buttons();
		});
		table.$wrapper.on("click change", () => requestAnimationFrame(() => picker?.update_item_buttons()));
		dialog.on_hide = () => details.remove();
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
