(() => {
	const summaries = new WeakMap();
	const status_colors = {
		Draft: "gray",
		Packing: "blue",
		Packed: "green",
		Shipped: "green",
		Cancelled: "red",
	};

	function render_packing_progress(frm) {
		const header = frm.body.children(".procurement-form-header");
		header.children(".bpak-form-progress").remove();
		const summary = summaries.get(frm.doc);
		if (!header.length || !summary?.planned_total) return;

		const block = $('<div class="sales-order-progress bpak-form-progress">').appendTo(header);
		const caption = $('<div class="sales-order-progress-caption">').appendTo(block);
		const label = __("Packing Progress");
		$("<span>").text(label).appendTo(caption);
		$("<strong>").text(`${summary.packed_total} / ${summary.planned_total}`).appendTo(caption);
		$("<progress>")
			.attr({ "aria-label": label, max: summary.planned_total, value: summary.packed_total })
			.appendTo(block);
	}

	function render_serial(frm) {
		const details = $('<dl class="bpak-serial-details">');
		for (const name of ["serial_no", "serial_number_template", "serial_no_series"]) {
			const field = frm.get_field(name);
			const value = frm.doc[name];
			if (!field || field.get_status() !== "Read" || Number(field.df.mask) || !value) continue;
			field.$wrapper.addClass("bpak-compact-field");
			const entry = $("<div>").appendTo(details);
			$("<dt>").text(__(field.df.label)).appendTo(entry);
			const content = $("<dd>").appendTo(entry);
			if (field.df.fieldtype === "Link") {
				$("<a>")
					.attr("href", frappe.utils.get_form_link(field.df.options, value))
					.text(value)
					.appendTo(content);
			} else {
				content.text(value);
			}
		}
		if (details.children().length) details.insertBefore(frm.layout.sections_dict.serial_section.body);
	}

	erpnext.bpak_form = {
		apply(frm, enabled) {
			$(frm.wrapper).toggleClass("bpak-form", enabled);
			frm.body.find(".bpak-serial-details").remove();
			frm.body.find(".bpak-compact-field").removeClass("bpak-compact-field");
			if (!enabled) return;
			render_serial(frm);
			render_packing_progress(frm);
		},
		set_packing_summary(frm, data) {
			summaries.set(frm.doc, data);
			render_packing_progress(frm);
		},
		get_title(frm) {
			for (const name of ["serial_no", "bpak_template_name", "bpak_template"]) {
				const field = frm.get_field(name);
				if (field && field.get_status() !== "None" && !Number(field.df.mask) && frm.doc[name])
					return frm.doc[name];
			}
			return null;
		},
		get_indicator(frm) {
			const field = frm.get_field("status");
			return field?.get_status() === "Read" && !Number(field.df.mask) && frm.doc.status
				? [__(frm.doc.status, null, "BpAK Status"), status_colors[frm.doc.status] || "gray"]
				: null;
		},
	};
})();
