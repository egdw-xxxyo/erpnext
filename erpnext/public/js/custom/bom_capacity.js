const open_bom_capacity = (bom) => frappe.set_route("query-report", "BOM Capacity Analysis", { bom });

frappe.ui.form.on("BOM", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus !== 1) return;
		frm.add_custom_button(__("How Many Can We Make"), () => open_bom_capacity(frm.doc.name));
	},
});

frappe.ui.form.on("Item", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.default_bom) return;
		frm.add_custom_button(__("How Many Can We Make"), () => open_bom_capacity(frm.doc.default_bom));
	},
});
