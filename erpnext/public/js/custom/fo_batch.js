const fo_reprint_reel_label = (frm) =>
	frappe
		.call({
			method: "erpnext.manufacturing.fo.labels.reprint_reel_label",
			args: { batch_no: frm.doc.name },
			freeze: true,
		})
		.then(({ message }) => frappe.show_alert({ message, indicator: "green" }));

const fo_length_gap = (frm) => {
	const nominal = flt(frm.doc.reel_km, 3);
	const actual = flt(frm.doc.measured_km, 3);
	if (frm.doc.needs_measurement) {
		frm.dashboard.set_headline_alert(
			frappe.utils.escape_html(
				__("Not measured yet: the reel is received by the manufacturer's length, {0} km", [
					format_number(nominal, null, 3),
				])
			),
			"yellow"
		);
		return;
	}
	if (!nominal || !actual) return;
	const gap = flt(actual - nominal, 3);
	const text = !gap
		? __("Actual length matches the manufacturer's: {0} km", [format_number(actual, null, 3)])
		: gap < 0
		? __("Actually {0} km shorter than the manufacturer stated: {1} km instead of {2} km", [
				format_number(-gap, null, 3),
				format_number(actual, null, 3),
				format_number(nominal, null, 3),
		  ])
		: __("Actually {0} km longer than the manufacturer stated: {1} km instead of {2} km", [
				format_number(gap, null, 3),
				format_number(actual, null, 3),
				format_number(nominal, null, 3),
		  ]);
	frm.dashboard.set_headline_alert(frappe.utils.escape_html(text), gap < 0 ? "red" : "green");
};

frappe.ui.form.on("Batch", {
	refresh(frm) {
		if (!frm.doc.qc_status || frm.is_new()) return;
		frm.add_custom_button(__("Print Reel Label"), () => fo_reprint_reel_label(frm));
		frm.add_custom_button(__("Fiber Reels Report"), () =>
			frappe.set_route("query-report", "Fiber Reels by Length", {
				view: "By Reel",
				item_code: frm.doc.item,
				show_empty: 1,
			})
		);
		fo_length_gap(frm);
	},
});
