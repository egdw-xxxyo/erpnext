frappe.ui.form.on("Project", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(
			__("Project Board"),
			() => frappe.set_route("project-board", frm.doc.name),
			__("View")
		);
	},
});

frappe.ui.form.on("Task", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.project) return;
		frm.add_custom_button(__("Project Board"), () =>
			frappe.set_route("project-board", frm.doc.project, { task: frm.doc.name })
		);
	},
});
