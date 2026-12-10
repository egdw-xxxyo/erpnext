frappe.ui.form.on("Firmware", {
	refresh(frm) {
		const field = frm.get_field("versions_html");
		field.$wrapper.empty();
		frm.add_custom_button(__("Load Preset"), () => load_preset(frm), __("Flash Configuration"));
		if (!frm.is_new() && frm.doc.flash_config) {
			frm.add_custom_button(__("Test Mapping"), () => test_mapping(frm), __("Flash Configuration"));
		}
		if (frm.is_new()) return;

		frm.add_custom_button(__("New Version"), () => {
			frappe.new_doc("Firmware Version", { firmware: frm.doc.name });
		});

		frappe.db
			.get_list("Firmware Version", {
				filters: { firmware: frm.doc.name },
				fields: ["name", "version", "status", "released_on", "sha256", "image_size", "source_tag"],
				order_by: "creation desc",
				limit: 100,
			})
			.then((rows) => {
				const esc = frappe.utils.escape_html;
				new erpnext.DataTable({
					parent: field.$wrapper,
					storage_key: "firmware-versions",
					max_height: "360px",
					rows,
					columns: [
						{ key: "version", label: __("Version"), pin: true, html: (r) => esc(r.version) },
						{ key: "status", label: __("Status"), html: (r) => esc(__(r.status)) },
						{
							key: "released_on",
							label: __("Released On"),
							html: (r) => (r.released_on ? frappe.datetime.str_to_user(r.released_on) : ""),
						},
						{ key: "source_tag", label: __("Release Tag"), html: (r) => esc(r.source_tag || "") },
						{ key: "sha256", label: "SHA-256", html: (r) => esc((r.sha256 || "").slice(0, 12)) },
					],
					on_row_click: (r) => frappe.set_route("Form", "Firmware Version", r.name),
				});
			});
	},
});

function load_preset(frm) {
	frappe.call({
		method: "erpnext.manufacturing.doctype.firmware.firmware.get_presets",
		callback(r) {
			const presets = r.message || [];
			frappe.prompt(
				{
					fieldname: "preset",
					fieldtype: "Select",
					label: __("Preset"),
					reqd: 1,
					options: presets.map((p) => p.name).join("\n"),
					description: presets.map((p) => `${p.name}: ${p.title}`).join("<br>"),
				},
				(values) => {
					frappe.call({
						method: "erpnext.manufacturing.doctype.firmware.firmware.get_preset",
						args: { name: values.preset },
						callback(res) {
							const preset = res.message || {};
							frm.set_value("flash_config", preset.flash_config);
							frm.clear_table("inputs");
							(preset.inputs || []).forEach((row) => frm.add_child("inputs", row));
							frm.refresh_field("inputs");
							frm.clear_table("attributes");
							(preset.attributes || []).forEach((row) =>
								frm.add_child("attributes", row)
							);
							frm.refresh_field("attributes");
							frappe.show_alert({ message: __("Preset loaded. Save to keep it"), indicator: "green" });
						},
					});
				},
				__("Load Preset"),
				__("Load")
			);
		},
	});
}

// Shows the bytes the configuration would write for sample input values, so a mapping can be
// checked without a board.
function test_mapping(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the firmware first: the test uses the saved configuration"));
		return;
	}
	const fields = (frm.doc.inputs || []).map((row) => ({
		fieldname: row.key,
		fieldtype: "Data",
		label: row.label || row.key,
		default: row.default,
	}));
	if (!fields.length) {
		call_preview(frm, {});
		return;
	}
	frappe.prompt(fields, (values) => call_preview(frm, values), __("Test Mapping"), __("Show Bytes"));
}

function call_preview(frm, values) {
	frappe.call({
		method: "erpnext.manufacturing.doctype.firmware.firmware.preview_writes",
		args: { firmware: frm.doc.name, values: JSON.stringify(values) },
		callback(r) {
			const esc = frappe.utils.escape_html;
			const rows = r.message || [];
			frappe.msgprint({
				title: __("Written to the board"),
				wide: true,
				message: rows.length
					? rows
							.map(
								(w) =>
									`<div><b>${esc(w.address)}</b> (${w.length} B)</div>` +
									`<pre style="white-space:pre-wrap;">${esc(w.hex)}</pre>`
							)
							.join("")
					: __("Nothing is written beside the firmware"),
			});
		},
	});
}
