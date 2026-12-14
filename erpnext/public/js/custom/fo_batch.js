const fo_reprint_reel_label = (frm) =>
	frappe
		.call({
			method: "erpnext.manufacturing.fo.labels.reprint_reel_label",
			args: { batch_no: frm.doc.name },
			freeze: true,
		})
		.then(({ message }) => frappe.show_alert({ message, indicator: "green" }));

frappe.ui.form.on("Batch", {
	refresh(frm) {
		if (!frm.doc.qc_status || frm.is_new()) return;
		frm.add_custom_button(__("Print Reel Label"), () => fo_reprint_reel_label(frm));
	},
});
