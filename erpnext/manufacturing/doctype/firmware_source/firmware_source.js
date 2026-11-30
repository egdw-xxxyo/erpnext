frappe.ui.form.on("Firmware Source", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Sync Releases"), () => {
			frappe.call({
				method: "erpnext.manufacturing.doctype.firmware_source.firmware_source.sync_now",
				args: { name: frm.doc.name },
				freeze: true,
				freeze_message: __("Downloading releases…"),
				callback(r) {
					const res = r.message || {};
					frappe.show_alert({
						message: res.error
							? __("Sync finished with errors: {0}", [res.error])
							: __("{0} new firmware version(s) imported", [res.created.length]),
						indicator: res.error ? "orange" : "green",
					});
					frm.reload_doc();
				},
			});
		});
	},
});
