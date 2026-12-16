(() => {
	const totals_sections = ["section_break0", "totals_section", "base_totals_section"];
	const receipt_sections = ["supplier_section", "custom_parcel_section"];
	const optional_fields = [
		"supplier_delivery_note",
		"apply_putaway_rule",
		"is_return",
		"custom_is_parcel",
		"custom_parcel_recipient_phone",
		"custom_parcel_recipient_name",
	];

	function apply(frm, enabled) {
		const finalized = enabled && Number(frm.doc.docstatus) > 0;
		for (const name of totals_sections) {
			frm.layout.sections_dict[name]?.wrapper.toggleClass("purchase-receipt-compact-card", enabled);
		}
		for (const name of receipt_sections) {
			frm.layout.sections_dict[name]?.wrapper.toggleClass("purchase-receipt-compact-card", finalized);
		}

		for (const name of [...optional_fields, "supplier_name"]) {
			const field = frm.get_field(name);
			if (!field) continue;
			const value = frm.doc[name];
			const empty = field.df.fieldtype === "Check" ? !Number(value) : !value;
			const duplicate = name === "supplier_name" && value === frm.doc.supplier;
			field.$wrapper.toggleClass(
				"purchase-receipt-summary-hidden",
				finalized && field.get_status() === "Read" && !Number(field.df.mask) && (empty || duplicate)
			);
		}

		if (enabled && !frm.is_new() && frm.doc.owner) {
			frm.body
				.children(".procurement-form-header")
				.find(".procurement-form-people")
				.addClass("purchase-receipt-author")
				.append($("<span>").text(`${__("Created")}:`), erpnext.entity.user(frm.doc.owner));
		}
	}

	erpnext.purchase_receipt_form = { apply };
})();
