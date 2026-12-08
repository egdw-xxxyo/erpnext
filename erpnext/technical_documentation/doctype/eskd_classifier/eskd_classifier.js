const ESKD_LEVELS = { 2: "Class", 3: "Subclass", 4: "Group", 5: "Subgroup", 6: "Kind" };

frappe.ui.form.on("ESKD Classifier", {
	refresh(frm) {
		if (frm.is_new() && frm.doc.code) frm.trigger("code");
		if (frm.doc.original_title && frm.doc.title !== frm.doc.original_title) {
			frm.add_custom_button(__("Revert to Imported Title"), () => {
				frm.set_value("title", frm.doc.original_title);
				frm.save();
			});
		}
	},
	code(frm) {
		const code = (frm.doc.code || "").trim();
		const valid = /^\d{2,6}$/.test(code);
		frm.set_value("level", valid ? ESKD_LEVELS[code.length] : "");
		frm.set_value("is_group", valid && code.length < 6 ? 1 : 0);
		frm.set_value("parent_eskd_classifier", valid && code.length > 2 ? code.slice(0, -1) : "");
	},
});
