frappe.ui.form.on("Item", {
	setup(frm) {
		frm.set_query("eskd_designation", () => ({
			query: "erpnext.technical_documentation.doctype.eskd_designation.eskd_designation.designation_query",
		}));
		frm.set_query("eskd_spec", () => ({ filters: { status: "Чинна" } }));
		frm.set_query("std_designation", () => ({ filters: { enabled: 1 } }));
	},
	refresh(frm) {
		erpnext.item_eskd.load_group_titles(frm);
	},
	item_group(frm) {
		if (!frm.is_new() || frm.doc.eskd_kind || !frm.doc.item_group) return;
		frappe
			.xcall("erpnext.technical_documentation.item_eskd.get_default_kind", {
				item_group: frm.doc.item_group,
			})
			.then((kind) => kind && frm.set_value("eskd_kind", kind));
	},
	eskd_kind(frm) {
		if (frm.doc.eskd_kind !== "Part or Assembly Unit") frm.set_value("eskd_designation", "");
		if (frm.doc.eskd_kind !== "Finished Product") frm.set_value("eskd_spec", "");
	},
});

frappe.provide("erpnext.item_eskd");

erpnext.item_eskd.load_group_titles = (frm) => {
	if (!frm.fields_dict.spec_group_title) return;
	frappe
		.xcall("erpnext.technical_documentation.item_eskd.get_group_titles")
		.then((titles) => frm.set_df_property("spec_group_title", "options", titles || []));
};
