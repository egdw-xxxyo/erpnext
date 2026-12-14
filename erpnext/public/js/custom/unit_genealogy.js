const open_unit_genealogy = (code, direction) =>
	frappe.set_route("query-report", "Unit Genealogy", { code, direction });

["Serial No", "Batch"].forEach((doctype) =>
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			if (frm.is_new()) return;
			frm.add_custom_button(
				__("Where Used"),
				() => open_unit_genealogy(frm.doc.name, "Where Used"),
				__("Genealogy")
			);
			if (doctype === "Serial No" && frm.doc.production_unit) {
				frm.add_custom_button(
					__("Components"),
					() => open_unit_genealogy(frm.doc.name, "Components"),
					__("Genealogy")
				);
			}
		},
	})
);
