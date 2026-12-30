// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on("BpAK", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.docstatus === 1) {
			frm.add_custom_button(
				__("Package"),
				() => {
					frappe.new_doc("Package", { bpak: frm.doc.name });
				},
				__("Create")
			);
			frm.add_custom_button(__("View Packages"), () => {
				frappe.set_route("List", "Package", { bpak: frm.doc.name });
			});
		}
		render_packed_summary(frm);
		setup_print_labels(frm);
	},
});

function setup_print_labels(frm) {
	if (frm.is_new() || !frappe.model.can_read("Label Template")) return;
	frappe.call({
		method: "frappe.client.get_list",
		args: {
			doctype: "Label Template",
			filters: { reference_doctype: "BpAK" },
			fields: ["name"],
		},
		callback: function (r) {
			let templates = (r.message || []).map((t) => ({ label_template: t.name }));
			if (!templates.length) return;
			frm.page.add_menu_item(__("Print Labels"), function () {
				erpnext.utils.open_simple_label_print_dialog({
					doctype: "BpAK",
					doc_name: frm.doc.name,
					label_templates: templates,
				});
			});
		},
	});
}

function render_packed_summary(frm) {
	let wrapper = frm.fields_dict.packed_summary_html && frm.fields_dict.packed_summary_html.$wrapper;
	if (!wrapper) return;
	if (frm.is_new()) {
		wrapper.empty();
		return;
	}
	const doc = frm.doc;
	frappe.call({
		method: "erpnext.stock.doctype.bpak.bpak.get_packed_summary",
		args: { bpak_name: doc.name },
		callback: function (r) {
			if (frm.doc !== doc) return;
			let d = r.message || { packages: [], packed_total: 0, planned_total: 0 };
			erpnext.bpak_form?.set_packing_summary(frm, d);
			let html = "";
			if (!d.packages.length) {
				html += `<p class="text-muted bpak-empty-packages">${__("No packages yet.")}</p>`;
			} else {
				html += `<div class="table-responsive bpak-package-table" tabindex="0" aria-label="${frappe.utils.escape_html(
					__("Packages")
				)}">
					<table class="table table-bordered">
					<thead><tr>
						<th>${__("Package")}</th>
						<th>${__("Status")}</th>
						<th>${__("Item")}</th>
						<th class="text-right">${__("Serial No / Qty")}</th>
					</tr></thead><tbody>`;
				d.packages.forEach((pkg) => {
					let items = pkg.items.length
						? pkg.items
						: [{ item_code: "", item_name: "", qty: 0, serial_no: "" }];
					items.forEach((it, idx) => {
						html += "<tr>";
						if (idx === 0) {
							let pkg_link = `<a href="/app/package/${encodeURIComponent(
								pkg.name
							)}">${frappe.utils.escape_html(pkg.name)}</a>`;
							html += `<td rowspan="${items.length}">${pkg_link}</td>`;
							html += `<td rowspan="${items.length}">${frappe.utils.escape_html(
								__(pkg.status || "", null, "BpAK Status")
							)}</td>`;
						}
						let item_label = it.item_code
							? `${frappe.utils.escape_html(it.item_code)}${
									it.item_name ? " — " + frappe.utils.escape_html(it.item_name) : ""
							  }`
							: `<span class="text-muted">${__("(empty)")}</span>`;
						html += `<td>${item_label}</td>`;
						let right = it.serial_no ? frappe.utils.escape_html(it.serial_no) : it.qty;
						html += `<td class="text-right">${right}</td>`;
						html += "</tr>";
					});
				});
				html += "</tbody></table></div>";
			}
			let pct = d.planned_total ? Math.round((d.packed_total / d.planned_total) * 100) : 0;
			html += `<div class="bpak-packing-total"><strong>${__("Packed {0} out of {1}", [
				d.packed_total,
				d.planned_total,
			])}</strong>`;
			if (d.planned_total) html += ` <span class="text-muted">(${pct}%)</span>`;
			html += "</div>";
			wrapper.html(html);
		},
	});
}
