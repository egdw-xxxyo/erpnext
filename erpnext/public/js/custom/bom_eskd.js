const BOM_ESKD_MODULE = "erpnext.technical_documentation";

frappe.ui.form.on("BOM", {
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("ESKD Designation"), () => erpnext.bom_eskd.open_dialog(frm));
		}
		erpnext.bom_eskd.highlight_rows(frm);
	},
	items_on_form_rendered: (frm) => erpnext.bom_eskd.highlight_rows(frm),
});

frappe.ui.form.on("BOM Item", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, ["specification_code", "eskd_spec_section"]).then((r) => {
			const item = r.message || {};
			frappe.model.set_value(cdt, cdn, "eskd_designation", item.specification_code || "");
			frappe.model.set_value(cdt, cdn, "eskd_section", item.eskd_spec_section || "");
		});
	},
});

frappe.provide("erpnext.bom_eskd");

erpnext.bom_eskd.highlight_rows = (frm) => {
	const grid = frm.fields_dict.items?.grid;
	if (!grid) return;
	const codes = [...new Set((frm.doc.items || []).map((row) => row.item_code).filter(Boolean))];
	if (!codes.length) return;
	frappe.db
		.get_list("Item", {
			filters: { name: ["in", codes] },
			fields: ["name", "eskd_kind", "eskd_spec_section"],
			limit: codes.length,
		})
		.then((items) => {
			const by_code = Object.fromEntries(items.map((item) => [item.name, item]));
			(grid.grid_rows || []).forEach((grid_row) => {
				const row = grid_row.doc;
				const item = by_code[row.item_code] || {};
				const missing =
					!row.eskd_designation &&
					(!row.eskd_section || item.eskd_kind === "Part or Assembly Unit");
				const $row = $(grid_row.row);
				$row.toggleClass("eskd-row-missing", missing).css(
					"background-color",
					missing ? "var(--yellow-50)" : ""
				);
				$row.find(".eskd-manual").remove();
				$row.css("outline", row.eskd_section_manual ? "1px solid var(--yellow-500)" : "");
				if (row.eskd_section_manual) {
					$(`<div class="eskd-manual small text-warning px-2"></div>`)
						.text(__("changed manually · from group: {0}", [__(item.eskd_spec_section || "—")]))
						.appendTo($row.find('[data-fieldname="eskd_section"]').first());
				}
			});
		});
};

erpnext.bom_eskd.render_table = (spec) => {
	const esc = frappe.utils.escape_html;
	const body = spec.sections
		.map((section) => {
			const rows = section.rows
				.map((row) => {
					const warn = row.warnings && row.warnings.length;
					const note = warn ? row.warnings.map(esc).join("<br>") : esc(row.note || "");
					return `<tr style="${warn ? "background: var(--yellow-50)" : ""}">
						<td class="text-center">${row.position || ""}</td>
						<td>${esc(row.designation || "")}</td>
						<td>${row.group_title ? `<div class="text-muted">${esc(row.group_title)}</div>` : ""}${esc(
						row.title || ""
					)}</td>
						<td class="text-right">${row.qty ?? ""} ${esc(row.uom || "")}</td>
						<td class="${warn ? "text-warning" : ""}">${note}</td>
					</tr>`;
				})
				.join("");
			return `<tr><td colspan="5" class="text-center">
					<u><b>${esc(section.title)}</b></u>
					<div class="small text-muted">${esc(section.sort_hint || "")}</div>
				</td></tr>${rows}`;
		})
		.join("");
	return `<div style="max-height: 55vh; overflow: auto">
		<table class="table table-sm">
			<thead><tr>
				<th style="width: 60px">${__("Pos.")} <span class="text-muted small">${__("auto-numbered")}</span></th>
				<th>${__("Designation Code")}</th><th>${__("Name")}</th>
				<th class="text-right">${__("Qty")}</th><th>${__("Note")}</th>
			</tr></thead>
			<tbody>${body}</tbody>
		</table>
	</div>
	<div class="small text-muted mt-2">
		${__("Positions 1–{0}: continuous across sections, automatic", [spec.positions])}
		· ${__("Warnings: {0}", [spec.warnings.length])}
	</div>`;
};

erpnext.bom_eskd.open_dialog = async (frm) => {
	const [spec, defaults] = await Promise.all([
		frappe.xcall(`${BOM_ESKD_MODULE}.bom_eskd.get_eskd_spec`, { bom: frm.doc.name }),
		frappe.xcall(`${BOM_ESKD_MODULE}.eskd_spec_print.get_print_defaults`),
	]);
	const signer = (fieldname, label) => ({
		fieldname,
		fieldtype: "Link",
		options: "Employee",
		label,
		description: __("Empty — signed by hand"),
		default: defaults[fieldname],
	});
	const dialog = new frappe.ui.Dialog({
		title: __("ESKD Specification"),
		size: "extra-large",
		fields: [
			{ fieldtype: "Section Break", label: __("Title Block") },
			{
				fieldname: "letter",
				fieldtype: "Select",
				label: __("Letter"),
				options: ["", "П", "Е", "Т", "О", "О1", "О2", "О3", "А", "Б"].join("\n"),
				default: defaults.letter,
			},
			signer("developer", __("Title block: Developed")),
			{ fieldtype: "Column Break" },
			signer("checker", __("Title block: Checked")),
			signer("tech_control", __("Title block: Technical Control")),
			{ fieldtype: "Column Break" },
			signer("norm_control", __("Title block: Standards Control")),
			signer("approver", __("Title block: Approved")),
			{ fieldtype: "Section Break" },
			{ fieldname: "spec_html", fieldtype: "HTML" },
		],
		primary_action_label: __("Print PDF"),
		primary_action(values) {
			const print = () =>
				open_url_post(`/api/method/${BOM_ESKD_MODULE}.eskd_spec_print.eskd_spec_pdf`, {
					bom: frm.doc.name,
					...values,
				});
			if (!spec.warnings.length) return print();
			const confirm = new frappe.ui.Dialog({
				title: __("There are warnings"),
				fields: [
					{
						fieldtype: "HTML",
						options: spec.warnings
							.map((w) => `<div>${frappe.utils.escape_html(w.message)}</div>`)
							.join(""),
					},
				],
				primary_action_label: __("Print anyway"),
				primary_action() {
					confirm.hide();
					print();
				},
				secondary_action_label: __("Cancel"),
				secondary_action: () => confirm.hide(),
			});
			confirm.show();
		},
		secondary_action_label: __("Close"),
		secondary_action: () => dialog.hide(),
	});
	dialog.fields_dict.spec_html.$wrapper.html(erpnext.bom_eskd.render_table(spec));
	dialog.show();
};
