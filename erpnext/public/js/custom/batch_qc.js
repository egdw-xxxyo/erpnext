const batch_return_from_reject = (frm) =>
	frappe.prompt(
		{
			fieldname: "reason",
			fieldtype: "Small Text",
			label: __("Reason"),
			reqd: 1,
		},
		({ reason }) =>
			frappe
				.call({
					method: "erpnext.manufacturing.flow.batch_qc.return_from_reject",
					args: { batch_no: frm.doc.name, reason },
					freeze: true,
				})
				.then(() => {
					frappe.show_alert({
						message: __("Batch {0} returned from reject", [frm.doc.name]),
						indicator: "green",
					});
					frm.reload_doc();
				}),
		__("Return from Reject"),
		__("Return from Reject")
	);

frappe.ui.form.on("Batch", {
	refresh(frm) {
		const can_return =
			!frm.is_new() &&
			frm.doc.qc_status === "Failed" &&
			!frm.doc.returned_from_reject &&
			frm.doc.__onload?.can_return;
		if (can_return) frm.add_custom_button(__("Return from Reject"), () => batch_return_from_reject(frm));
	},
});
