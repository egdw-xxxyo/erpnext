frappe.ui.form.on("ESKD Prefix", {
	refresh(frm) {
		if (frm.is_new() || !frm.perm[0].write) return;
		frm.set_df_property("prefix", "read_only", 0);
	},
	prefix(frm) {
		const value = (frm.doc.prefix || "").trim();
		if (frm.is_new() || !value || value === frm.docname) return;
		frappe
			.xcall("frappe.model.rename_doc.update_document_title", {
				doctype: frm.doctype,
				docname: frm.docname,
				name: value,
			})
			.then((new_name) => frappe.set_route("Form", frm.doctype, new_name || value))
			.catch(() => frm.reload_doc());
	},
});
