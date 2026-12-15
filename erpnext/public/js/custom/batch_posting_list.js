(() => {
	const base = frappe.listview_settings["Batch"] || {};
	const marked = (text) => `<span class="text-warning">${text}</span>`;
	frappe.listview_settings["Batch"] = {
		...base,
		add_fields: [...(base.add_fields || []), "awaiting_posting", "needs_measurement"],
		get_indicator: (doc) =>
			doc.awaiting_posting
				? [__("Not posted"), "orange", "awaiting_posting,=,1"]
				: doc.needs_measurement
				? [__("Needs measurement"), "yellow", "needs_measurement,=,1"]
				: base.get_indicator?.(doc),
		formatters: {
			...(base.formatters || {}),
			batch_qty: (value, df, doc) =>
				doc.awaiting_posting ? marked(__("Not posted")) : frappe.format(value, df, null, doc),
			measured_km: (value, df, doc) =>
				doc.needs_measurement
					? marked(__("Measurement pending"))
					: frappe.format(value, df, null, doc),
		},
	};
})();
