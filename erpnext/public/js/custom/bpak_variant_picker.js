(() => {
	if (erpnext.selling.make_bpak_variant_picker) return;
	const { read_component_snapshot } = erpnext.sales_item_variants;
	const pickers = new WeakMap();

	function variant_plan(variant, stock_uom) {
		const parts = read_component_snapshot(variant.component_snapshot);
		const items =
			variant.packing_mode === "Components"
				? parts
				: [{ item_code: variant.item_code, item_name: variant.item_name, stock_uom }];
		return items.map((item) => ({
			item_code: item.item_code,
			item_name: item.item_name,
			uom: item.stock_uom,
			qty: variant.qty,
			selected_variant: variant.item_code,
		}));
	}

	function mount(frm, wrapper, panel, model) {
		let picker;
		const apply = async (items, variants) => {
			await model.write(items, variants);
			picker.refresh_selected();
		};
		picker = erpnext.selling.mount_bpak_variant_picker(frm, wrapper, panel, {
			name: model.name,
			editable: model.editable,
			selections: model.variants,
			async add_variant(selection, stock_uom) {
				const variant = {
					...selection,
					qty: 1,
					packing_mode: read_component_snapshot(selection.component_snapshot).length
						? "Components"
						: "Finished Item",
				};
				await apply(
					[...model.items(), ...variant_plan(variant, stock_uom)],
					[...model.variants(), variant]
				);
			},
			render_selected(parent) {
				const variants = model.variants();
				panel.toggle(variants.length > 0);
				parent.empty();
				if (!variants.length) return;
				$("<h5>").text(__("Selected Variants")).appendTo(parent);
				for (const variant of variants) {
					const belongs = (row) => row.selected_variant === variant.item_code;
					const card = $(
						'<article class="sales-item-variant-card sales-item-variant-card-head">'
					).appendTo(parent);
					const details = $("<details>").appendTo(card);
					$("<summary>")
						.text(variant.item_name || variant.item_code)
						.appendTo(details);
					$('<span class="sales-order-variant-meta">').text(variant.item_code).appendTo(details);
					$("<p class='small mb-2'>")
						.text(variant.configuration_summary || "")
						.css("white-space", "pre-line")
						.appendTo(details);
					const components = model.items().filter(belongs);
					if (components.length) {
						const list = $("<ul class='small mb-0'>").appendTo(details);
						for (const item of components)
							$("<li>")
								.text(`${item.item_name || item.item_code} × ${flt(item.qty)}`)
								.appendTo(list);
					}
					const actions = $('<div class="sales-order-variant-card-actions">').appendTo(card);
					const qty = $('<label class="sales-order-variant-quantity">').appendTo(actions);
					$("<small>").text(__("Quantity")).appendTo(qty);
					if (!model.editable) {
						$("<strong>").text(variant.qty).appendTo(qty);
						$("<span>").text(__(variant.packing_mode)).appendTo(actions);
						continue;
					}
					const update = async (changes, replace_plan) => {
						const updated = { ...variant, ...changes };
						const variants = model
							.variants()
							.map((row) => (row.item_code === updated.item_code ? updated : row));
						const items = model.items();
						if (replace_plan) {
							const result = await frappe.db.get_value("Item", variant.item_code, "stock_uom");
							if (picker.current)
								await apply(
									[
										...items.filter((row) => !belongs(row)),
										...variant_plan(updated, result.message?.stock_uom),
									],
									variants
								);
						} else {
							const delta = updated.qty - variant.qty;
							await apply(
								items.map((row) =>
									belongs(row) ? { ...row, qty: flt(row.qty) + delta } : row
								),
								variants
							);
						}
					};
					$('<input type="number" min="1" step="1" required class="form-control">')
						.val(variant.qty)
						.appendTo(qty)
						.on("change", async (event) => {
							const value = Number(event.currentTarget.value);
							if (!Number.isInteger(value) || value < 1) {
								event.currentTarget.reportValidity();
								event.currentTarget.value = variant.qty;
								return;
							}
							await update({ qty: value }, false);
						});
					if (read_component_snapshot(variant.component_snapshot).length) {
						const mode = $('<select class="form-control w-auto">')
							.attr("aria-label", __("Packing Mode"))
							.appendTo(actions);
						for (const value of ["Finished Item", "Components"])
							$("<option>").val(value).text(__(value)).appendTo(mode);
						mode.val(variant.packing_mode).on("change", () =>
							update({ packing_mode: mode.val() }, true)
						);
					}
					const remove = __("Remove {0}", [variant.item_name || variant.item_code]);
					$('<button type="button" class="btn btn-default btn-xs sales-order-variant-remove">')
						.attr({ title: remove, "aria-label": remove })
						.html(frappe.utils.icon("trash-2", "sm"))
						.appendTo(actions)
						.on("click", () =>
							apply(
								model.items().filter((row) => !belongs(row)),
								model.variants().filter((row) => row.item_code !== variant.item_code)
							)
						);
				}
			},
		});
		return picker;
	}

	erpnext.selling.make_bpak_variant_picker = mount;

	frappe.ui.form.on("BpAK", {
		refresh(frm) {
			const wrapper = frm.get_field("variant_picker")?.$wrapper;
			const panel = frm.get_field("selected_variants_panel")?.$wrapper;
			if (!wrapper?.length || !panel?.length) return;
			pickers.set(
				frm,
				mount(frm, wrapper, panel, {
					name: frm.is_new() ? null : frm.doc.name,
					editable: !Number(frm.doc.docstatus) && frm.has_perm(frm.is_new() ? "create" : "write"),
					items: () => frm.doc.planned_items || [],
					variants: () => frm.doc.selected_variants || [],
					async write(items, variants) {
						await frm.set_value({
							planned_items: items.map((row) => ({ ...row })),
							selected_variants: variants.map((row) => ({ ...row })),
						});
					},
				})
			);
		},
	});
	function refresh_plan(frm) {
		pickers.get(frm)?.refresh_selected();
	}
	frappe.ui.form.on("BpAK Planned Item", {
		item_code: refresh_plan,
		qty: refresh_plan,
		planned_items_remove: refresh_plan,
	});
})();
