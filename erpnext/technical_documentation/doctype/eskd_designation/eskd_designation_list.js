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
