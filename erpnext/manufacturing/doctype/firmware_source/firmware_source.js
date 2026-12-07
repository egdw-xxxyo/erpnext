frappe.ui.form.on("Firmware Source", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Check Files"), () => {
			frappe.call({
				method: "erpnext.manufacturing.doctype.firmware_source.firmware_source.preview_files",
				args: { name: frm.doc.name },
				freeze: true,
				freeze_message: __("Reading releases…"),
				callback(r) {
					const dialog = new frappe.ui.Dialog({
						title: __("Files in the latest releases"),
						size: "extra-large",
					});
					const esc = frappe.utils.escape_html;
					new erpnext.DataTable({
						parent: dialog.body,
						storage_key: "firmware-source-files",
						max_height: "60vh",
						rows: r.message || [],
						columns: [
							{ key: "release", label: __("Release"), pin: true, html: (x) => esc(x.release || "") },
							{ key: "state", label: __("State"), html: (x) => esc(x.state) },
							{ key: "file", label: __("File"), html: (x) => esc(x.file) },
							{
								key: "size",
								label: __("Size"),
								align: "right",
								value: (x) => flt(x.size),
								html: (x) => (x.size ? (x.size / 1024).toFixed(0) + " KB" : ""),
							},
							{
								key: "target",
								label: __("Picked For"),
								html: (x) => (x.target ? `<b>${esc(x.target)}</b>` : "—"),
							},
						],
					});
					dialog.show();
				},
			});
		});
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
