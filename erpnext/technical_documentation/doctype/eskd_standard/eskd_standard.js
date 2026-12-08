frappe.ui.form.on("ESKD Standard", {
	designation(frm) {
		if (frm.doc.category || !frm.doc.designation) return;
		frappe
			.xcall("erpnext.technical_documentation.doctype.eskd_standard.eskd_standard.suggest_category", {
				designation: frm.doc.designation,
			})
			.then((category) => category && frm.set_value("category", category));
	},
});
