const batch_qty_formatter = (value, df, options, doc) =>
	doc?.awaiting_posting
		? `<span class="text-warning">${__("Not posted")}</span>`
		: frappe.form.formatters.Float(value, df, options, doc);

frappe.ui.form.on("Batch", {
	refresh(frm) {
		const field = frm.fields_dict.batch_qty;
		if (!field || field.df.formatter === batch_qty_formatter) return;
		field.df.formatter = batch_qty_formatter;
		field.refresh();
	},
});
