frappe.listview_settings["ESKD Designation"] = {
	add_fields: ["status", "prefix", "classifier"],
	get_indicator(doc) {
		return doc.status === "Annulled"
			? [__("Annulled"), "red", "status,=,Annulled"]
			: [__("Valid"), "green", "status,=,Valid"];
	},
	onload(listview) {
		listview.page.fields_dict.prefix?.get_query &&
			(listview.page.fields_dict.prefix.get_query = () => {
				const company = listview.page.fields_dict.company?.get_value();
				return { filters: company ? { company } : {} };
			});
	},
	refresh(listview) {
		erpnext.eskd_designation_list.render_next_free(listview);
		erpnext.eskd_designation_list.render_items_column(listview);
	},
};

frappe.provide("erpnext.eskd_designation_list");

erpnext.eskd_designation_list.render_next_free = (listview) => {
	listview.$result.siblings(".eskd-next-free").remove();
	const rows = listview.data || [];
	const pairs = new Set(rows.map((d) => `${d.prefix}|${d.classifier}`));
	if (rows.length === 0 || pairs.size !== 1) return;
	const { prefix, classifier } = rows[0];
	frappe
		.xcall("erpnext.technical_documentation.doctype.eskd_designation.eskd_designation.get_reg_no_hint", {
			prefix,
			classifier,
		})
		.then((hint) => {
			listview.$result.siblings(".eskd-next-free").remove();
			$(`<div class="eskd-next-free text-muted small p-3"></div>`)
				.text(
					__("Next free number for {0}: {1}", [
						`${prefix}.${classifier}`,
						String(hint.next_free).padStart(3, "0"),
					])
				)
				.insertAfter(listview.$result);
		});
};

erpnext.eskd_designation_list.render_items_column = (listview) => {
	const rows = listview.data || [];
	const $head = listview.$result.find(".list-row-head .level-left");
	listview.$result.find(".eskd-items-col").remove();
	if (!rows.length || !$head.length) return;

	const esc = frappe.utils.escape_html;
	$head.append(`<div class="list-row-col eskd-items-col hidden-xs">${__("Linked Items")}</div>`);
	frappe
		.xcall("erpnext.technical_documentation.doctype.eskd_designation.eskd_designation.get_item_summary", {
			designations: rows.map((d) => d.name),
		})
		.then((summary) => {
			listview.$result.find(".eskd-items-col").not(".list-row-head .eskd-items-col").remove();
			listview.$result.find(".list-row-container .list-row").each(function () {
				const name = decodeURIComponent(
					$(this).find(".level-left a[data-name]").first().attr("data-name") || ""
				);
				const items = summary[name];
				if (items === undefined) return;
				const html = items.length
					? `<b>${items.length}</b>: ${items
							.slice(0, 2)
							.map((i) => `<a href="/desk/item/${encodeURIComponent(i)}">${esc(i)}</a>`)
							.join(", ")}${items.length > 2 ? "…" : ""}`
					: `<span class="text-muted">${__("not linked")}</span>`;
				$(this)
					.find(".level-left")
					.append(`<div class="list-row-col eskd-items-col hidden-xs">${html}</div>`);
			});
		});
};
