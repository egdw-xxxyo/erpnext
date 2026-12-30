(() => {
	const plan_api = "erpnext.stock.doctype.bpak.bpak_plan";
	const bpak_api = "erpnext.stock.doctype.bpak.bpak";
	const create_label = () => __("Create new BpAK");
	const from_order_label = () => __("Create BpAK from Order Items");
	const import_label = () => __("Refresh Items");

	erpnext.selling.setup_bpak_create_button = function (frm) {
		const grid = frm.get_field("bpaks")?.grid;
		if (!grid) return;
		const editable =
			frm.doc.delivered_in_bpaks &&
			!Number(frm.doc.docstatus) &&
			frm.has_perm(frm.is_new() ? "create" : "write");
		const can_create = editable && frappe.model.can_create("BpAK") && frappe.model.can_submit("BpAK");
		for (const [label, show, action] of [
			[create_label(), can_create, () => open_create_dialog(frm, false)],
			[from_order_label(), can_create, () => open_create_dialog(frm, true)],
			[import_label(), editable && frappe.model.can_read("BpAK"), () => import_plan(frm)],
		]) {
			if (show) grid.add_custom_button(label, action);
			else grid.custom_buttons?.[label]?.addClass("hidden");
		}
	};

	function stock_qty(row) {
		return flt(flt(row.qty) * (flt(row.conversion_factor) || 1), 6);
	}

	function order_plan(frm) {
		const items = (frm.doc.items || []).filter((row) => row.item_code && stock_qty(row) > 0);
		const variants = (frm.doc.selected_variants || []).flatMap((variant) => {
			const rows = items.filter((row) => row.selected_variant === variant.item_code);
			if (!rows.length) return [];
			return [
				{
					...variant,
					qty: variant.configuration_qty || Math.floor(Math.min(...rows.map(stock_qty))),
					packing_mode: rows.some((row) => row.item_code === variant.item_code)
						? "Finished Item"
						: "Components",
				},
			];
		});
		return {
			items: items.map((row) => ({
				item_code: row.item_code,
				item_name: row.item_name,
				qty: stock_qty(row),
				uom: row.stock_uom || row.uom,
				selected_variant: row.selected_variant,
			})),
			variants,
		};
	}

	function open_create_dialog(frm, from_order) {
		const source = from_order ? order_plan(frm) : { items: [], variants: [] };
		if (from_order && !source.items.length) {
			frappe.show_alert({ message: __("Add at least one item."), indicator: "orange" });
			return;
		}
		const doc = frm.doc;
		const dialog = new frappe.ui.Dialog({
			title: from_order ? from_order_label() : create_label(),
			size: "extra-large",
			fields: [
				{
					fieldname: "bpak_template",
					fieldtype: "Link",
					label: __("BpAK Template"),
					options: "BpAK Template",
					reqd: 1,
					get_query: () => ({ filters: { disabled: 0 } }),
				},
				{ fieldname: "selected_variants", fieldtype: "HTML" },
				{
					fieldname: "items",
					fieldtype: "Table",
					label: __("Planned Items"),
					in_place_edit: true,
					data: source.items,
					fields: [
						{
							fieldtype: "Link",
							fieldname: "item_code",
							options: "Item",
							label: __("Item"),
							in_list_view: 1,
							reqd: 1,
							columns: 5,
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
							read_only: 1,
							fetch_from: "item_code.stock_uom",
							columns: 2,
						},
						{ fieldtype: "Data", fieldname: "selected_variant", hidden: 1 },
					],
				},
				{ fieldname: "variant_picker", fieldtype: "HTML" },
			],
			secondary_action_label: frm.is_new() ? undefined : __("Open Full Form"),
			secondary_action: frm.is_new()
				? undefined
				: () => {
						const bpak_template = dialog.get_value("bpak_template");
						const items = dialog.get_value("items") || [];
						dialog.hide();
						frappe.new_doc(
							"BpAK",
							{ sales_order: doc.name, customer: doc.customer, bpak_template },
							(bpak) => {
								for (const item of items.filter((row) => row.item_code))
									Object.assign(frappe.model.add_child(bpak, "planned_items"), {
										item_code: item.item_code,
										item_name: item.item_name,
										qty: item.qty,
										uom: item.uom,
										selected_variant: item.selected_variant,
									});
								for (const variant of source.variants)
									Object.assign(frappe.model.add_child(bpak, "selected_variants"), {
										item_code: variant.item_code,
										item_name: variant.item_name,
										qty: variant.qty,
										packing_mode: variant.packing_mode,
										configuration_summary: variant.configuration_summary,
										component_snapshot: variant.component_snapshot,
									});
							}
						);
				  },
			primary_action_label: __("Create & Attach"),
			async primary_action({ bpak_template, items }) {
				if (frm.doc !== doc) return;
				if (!items?.some((row) => row.item_code)) {
					dialog.set_alert(__("Add at least one item."), "warning");
					return;
				}
				dialog.clear_alert();
				dialog.disable_primary_action();
				try {
					const result = await frappe.xcall(
						`${bpak_api}.create_and_attach`,
						{
							bpak_template,
							items,
							selected_variants: source.variants,
							sales_order: frm.is_new() ? null : doc.name,
							customer: doc.customer,
						},
						"POST",
						{ freeze: true, freeze_message: __("Creating BpAK...") }
					);
					if (frm.doc !== doc) return;
					frm.add_child("bpaks", {
						bpak: result.name,
						bpak_template,
						serial_no: result.serial_no,
						status: result.status,
					});
					frm.dirty();
					frm.refresh_field("bpaks");
					dialog.hide();
					frappe.show_alert({
						message: __("BpAK {0} created and attached", [result.name]),
						indicator: "green",
					});
				} finally {
					dialog.enable_primary_action();
				}
			},
		});
		const table = dialog.get_field("items");
		erpnext.utils.show_single_use_dialog(dialog);
		const picker = erpnext.selling.make_bpak_variant_picker(
			frm,
			dialog.get_field("variant_picker").$wrapper,
			dialog.get_field("selected_variants").$wrapper,
			{
				editable: true,
				items: () => table.get_value() || [],
				variants: () => source.variants,
				write(items, variants) {
					source.variants = variants;
					table.df.data = items;
					table.grid.refresh();
				},
			}
		);
		table.$wrapper.on("change click", () => requestAnimationFrame(() => picker.refresh_selected()));
	}

	function make_comparison(doc, plan) {
		const rows_by_code = new Map();
		const incoming_by_code = new Map();
		const current_variants = new Map((doc.selected_variants || []).map((row) => [row.item_code, row]));
		for (const row of doc.items || []) {
			if (!row.item_code) continue;
			if (!rows_by_code.has(row.item_code)) rows_by_code.set(row.item_code, []);
			rows_by_code.get(row.item_code).push(row);
		}
		for (const row of plan.items)
			incoming_by_code.set(row.item_code, (incoming_by_code.get(row.item_code) || 0) + 1);
		const groups = new Map(plan.variants.map((variant) => [variant.item_code, { variant, lines: [] }]));
		for (const item of plan.items) {
			const existing = rows_by_code.get(item.item_code) || [];
			let matching = existing.filter((row) => (row.selected_variant || "") === item.selected_variant);
			if (!matching.length && incoming_by_code.get(item.item_code) === 1) {
				matching = item.selected_variant ? existing.filter((row) => !row.selected_variant) : existing;
			}
			const qty = flt(
				matching.reduce((total, row) => total + stock_qty(row), 0),
				6
			);
			const row = matching.length === 1 ? matching[0] : null;
			const different = qty !== item.qty;
			const assign = Boolean(item.selected_variant && row && !row.selected_variant);
			const line = {
				item,
				row,
				qty,
				changed: !matching.length || different || assign,
				blocked:
					!item.sellable ||
					item.qty <= 0 ||
					(matching.length > 1 &&
						(different ||
							matching.some((row) => !row.selected_variant && item.selected_variant))),
			};
			if (item.selected_variant) groups.get(item.selected_variant).lines.push(line);
			else groups.set(`item:${item.item_code}`, { lines: [line] });
		}
		for (const [key, group] of groups) {
			const variant = group.variant;
			const existing = current_variants.get(key);
			const old_codes = new Set(
				(doc.items || []).filter((row) => row.selected_variant === key).map((row) => row.item_code)
			);
			const variant_conflict =
				variant &&
				existing &&
				((existing.configuration_summary &&
					existing.configuration_summary !== variant.configuration_summary) ||
					(old_codes.size &&
						(old_codes.size !== group.lines.length ||
							group.lines.some(({ item }) => !old_codes.has(item.item_code)))));
			group.blocked = variant_conflict || group.lines.some((line) => line.blocked);
			group.changed =
				group.lines.some((line) => line.changed) ||
				(variant && variant.qty !== existing?.configuration_qty);
		}
		return [...groups.values()];
	}

	async function import_plan(frm) {
		const doc = frm.doc;
		const bpaks = doc.bpaks?.map((row) => row.bpak).filter(Boolean);
		if (!bpaks?.length) {
			frappe.show_alert({
				message: __("No BpAK linked to this Sales Order."),
				indicator: "orange",
			});
			return;
		}
		const data = await frappe.xcall(
			`${plan_api}.get_order_import`,
			{ bpaks, sales_order: frm.is_new() ? null : doc.name },
			"POST",
			{ freeze: true }
		);
		if (frm.doc !== doc) return;
		const groups = make_comparison(doc, data);
		if (!groups.some((group) => group.changed || group.blocked)) {
			frappe.show_alert(__("Order items already match the BpAK plan."));
			return;
		}
		if (!(doc.items || []).some((row) => row.item_code) && !groups.some((group) => group.blocked)) {
			await apply_import(
				frm,
				groups.filter((group) => group.changed && !group.blocked)
			);
			return;
		}
		const dialog = new frappe.ui.Dialog({
			title: __("Compare BpAK Plan"),
			size: "large",
			fields: [{ fieldname: "comparison", fieldtype: "HTML" }],
			primary_action_label: __("Apply Selected Changes"),
			async primary_action() {
				const selected = choices
					.filter(({ input }) => input.prop("checked"))
					.map(({ group }) => group);
				if (!selected.length || frm.doc !== doc) return;
				dialog.disable_primary_action();
				try {
					await apply_import(frm, selected);
					dialog.hide();
				} finally {
					dialog.enable_primary_action();
				}
			},
		});
		const output = $('<div class="bpak-order-comparison">').appendTo(
			dialog.get_field("comparison").$wrapper
		);
		const choices = groups.map((group) => {
			const fieldset = $("<fieldset>").appendTo(output);
			const label = $("<label class='d-flex align-items-center gap-2'>").appendTo(fieldset);
			const input = $('<input type="checkbox">')
				.prop("disabled", group.blocked || !group.changed)
				.appendTo(label);
			const variant = group.variant;
			$("<strong>")
				.text(
					variant
						? `${variant.item_name || variant.item_code} × ${variant.qty}`
						: group.lines[0].item.item_name || group.lines[0].item.item_code
				)
				.appendTo(label);
			if (group.blocked)
				$('<div class="text-muted small">')
					.text(__("Review matching order lines manually before updating this group."))
					.appendTo(fieldset);
			const table = $('<table class="table">').appendTo(fieldset);
			const header = $("<tr>").appendTo($("<thead>").appendTo(table));
			for (const title of [__("Item"), __("In Sales Order"), __("In BpAK")])
				$("<th>").text(title).appendTo(header);
			const body = $("<tbody>").appendTo(table);
			for (const line of group.lines) {
				const row = $("<tr>").appendTo(body);
				$("<td>")
					.text(line.item.item_name || line.item.item_code)
					.appendTo(row);
				$("<td>").text(line.qty).appendTo(row);
				$("<td>")
					.text(`${line.item.qty}${line.item.uom ? ` ${__(line.item.uom)}` : ""}`)
					.appendTo(row);
			}
			return { group, input };
		});
		erpnext.utils.show_single_use_dialog(dialog);
		if (!choices.some(({ group }) => group.changed && !group.blocked)) dialog.disable_primary_action();
	}

	async function apply_import(frm, groups) {
		const doc = frm.doc;
		const added = [];
		const added_variants = [];
		const lines = groups.flatMap((group) => group.lines).filter((line) => line.changed);
		const previous_rows = new Map(
			lines
				.filter((line) => line.row)
				.map(({ row }) => [
					row,
					{
						qty: row.qty,
						stock_qty: row.stock_qty,
						selected_variant: row.selected_variant,
					},
				])
		);
		const previous_quantities = new Map();
		frappe.dom.freeze(__("Refreshing items..."));
		try {
			for (const line of lines) {
				if (line.row) continue;
				const row = frm.add_child("items", {
					qty: line.item.qty,
					delivery_date: doc.delivery_date,
					warehouse: doc.set_warehouse,
				});
				added.push(row);
				await frappe.model.set_value(row.doctype, row.name, "item_code", line.item.item_code);
				await new Promise((resolve) => frappe.after_ajax(resolve));
				if (row.item_code !== line.item.item_code)
					frappe.throw(__("Could not add selected variant."));
				line.row = row;
			}
			for (const { variant } of groups) {
				if (!variant) continue;
				const selected = doc.selected_variants?.find((row) => row.item_code === variant.item_code);
				if (selected) {
					previous_quantities.set(selected, selected.configuration_qty);
					selected.configuration_qty = variant.qty;
				} else
					added_variants.push(
						frm.add_child("selected_variants", { ...variant, configuration_qty: variant.qty })
					);
			}
			for (const { row, item } of lines) {
				const factor = flt(row.conversion_factor) || 1;
				row.qty = flt(item.qty / factor, 6);
				row.stock_qty = item.qty;
				if (item.selected_variant) row.selected_variant = item.selected_variant;
			}
			frm.dirty();
			await frm.cscript.calculate_taxes_and_totals();
			for (const row of [...(doc.items || [])])
				if (!row.item_code) frappe.model.clear_doc(row.doctype, row.name);
			const needs_price = added.some((row) => !flt(row.rate));
			frappe.show_alert({
				message: needs_price
					? __("Review imported items with zero prices before submitting.")
					: __("Items and variants refreshed from the BpAK plan."),
				indicator: needs_price ? "orange" : "green",
			});
		} catch (error) {
			for (const row of [...added, ...added_variants]) frappe.model.clear_doc(row.doctype, row.name);
			for (const [row, fields] of previous_rows) Object.assign(row, fields);
			for (const [variant, quantity] of previous_quantities) variant.configuration_qty = quantity;
			throw error;
		} finally {
			frappe.dom.unfreeze();
			frm.refresh_field("items");
			erpnext.selling.refresh_selected_variants(frm);
		}
	}
})();
