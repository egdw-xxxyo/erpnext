frappe.ui.form.on("BOM Operation", {
	firmware(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "firmware_version", null);
	},
});

frappe.ui.form.on("BOM", {
	setup(frm) {
		frm.set_query("firmware_version", "operations", (doc, cdt, cdn) => ({
			filters: { firmware: locals[cdt][cdn].firmware, status: "Released" },
		}));
	},
});
