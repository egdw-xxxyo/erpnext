frappe.ui.form.on("Workstation", {
	refresh(frm) {
		if (frm.is_new()) return;
		frappe.db
			.get_list("Label Template", {
				filters: { reference_doctype: "Workstation" },
				fields: ["name"],
			})
			.then((templates) => {
				if (!templates.length) return;
				frm.page.add_menu_item(__("Print Labels"), () =>
					erpnext.utils.open_simple_label_print_dialog({
						doctype: "Workstation",
						doc_name: frm.doc.name,
						label_templates: templates.map(({ name }) => ({ label_template: name })),
					})
				);
			});
	},
});
