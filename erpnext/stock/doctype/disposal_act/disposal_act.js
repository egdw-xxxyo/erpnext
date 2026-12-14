const DISPOSAL_ROWS = "erpnext.stock.doctype.disposal_act.disposal_act.stock_rows";

frappe.ui.form.on("Disposal Act", {
	setup(frm) {
		frm.set_query("warehouse", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
		frm.set_query("reason", "items", () => ({ filters: { disabled: 0 } }));
		frm.set_query("batch_no", "items", (doc, cdt, cdn) => ({
			filters: { item: locals[cdt][cdn].item_code },
		}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Fill from Warehouse"), () => fill_from_warehouse(frm));
		}
	},
});

function fill_from_warehouse(frm) {
	if (!frm.doc.warehouse) {
		frappe.msgprint(__("Choose the warehouse first"));
		return;
	}
	frappe
		.call(DISPOSAL_ROWS, { warehouse: frm.doc.warehouse, item_code: frm.doc.item_code || null })
		.then(({ message }) => {
			const rows = message || [];
			if (!rows.length) {
				frappe.msgprint(__("Nothing on stock in {0}", [frm.doc.warehouse]));
				return;
			}
			frm.clear_table("items");
			rows.forEach((row) => frm.add_child("items", row));
			frm.refresh_field("items");
			frm.dirty();
			frappe.show_alert({ message: __("{0} rows added", [rows.length]), indicator: "green" });
		});
}
