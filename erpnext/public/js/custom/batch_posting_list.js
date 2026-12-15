(() => {
	const base = frappe.listview_settings["Batch"] || {};
	frappe.listview_settings["Batch"] = {
		...base,
		add_fields: [...(base.add_fields || []), "awaiting_posting"],
		get_indicator: (doc) =>
			doc.awaiting_posting
				? [__("Not posted"), "orange", "awaiting_posting,=,1"]
				: base.get_indicator?.(doc),
		formatters: {
			...(base.formatters || {}),
			batch_qty: (value, df, doc) =>
				doc.awaiting_posting
					? `<span class="text-warning">${__("Not posted")}</span>`
					: frappe.format(value, df, null, doc),
		},
	};
})();
