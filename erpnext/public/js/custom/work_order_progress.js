const wo_esc = (value) =>
	frappe.utils.escape_html(value === null || value === undefined ? "" : String(value));

const wo_count = (label, value, style) =>
	value ? `<span class="indicator-pill ${style}">${wo_esc(value)} ${label}</span>` : "";

const wo_stage_html = (s, number) => `
	<div class="wo-stage">
		<span class="wo-no">${number}</span>
		<span class="wo-name">${wo_esc(s.stage_name)}${
	s.branch ? ` <span class="text-muted small">· ${wo_esc(s.branch)}</span>` : ""
}</span>
		<span class="wo-counts">
			${wo_count(__("waiting"), s.waiting, "gray")}
			${wo_count(__("in work"), s.working, "blue")}
			${wo_count(__("passed"), s.passed, "green")}
			${wo_count(__("in repair"), s.repair, "orange")}
			${wo_count(__("scrapped"), s.scrapped, "red")}
		</span>
	</div>`;

const wo_progress_html = (data) => `
	<div class="wo-progress">
		${data.stages.map((s, i) => wo_stage_html(s, i + 1)).join("")}
		${
			data.short.length
				? `<div class="wo-short">${__("Not enough")}: ${data.short
						.map((p) => `${wo_esc(p.item_name)} (${wo_esc(p.short)} ${wo_esc(p.uom)})`)
						.join(", ")}</div>`
				: ""
		}
		<a class="wo-open small">${__("Open the route overview for this work order")}: ${wo_esc(data.route)} →</a>
	</div>`;

const wo_styles = () => {
	if (document.getElementById("wo-progress-styles")) return;
	$(`<style id="wo-progress-styles">
		.wo-progress .wo-stage { display: flex; gap: 8px; align-items: center; padding: 4px 0; border-bottom: 1px solid var(--border-color); }
		.wo-progress .wo-no { min-width: 18px; color: var(--text-muted); }
		.wo-progress .wo-name { flex: 1; }
		.wo-progress .wo-counts { display: flex; gap: 4px; flex-wrap: wrap; justify-content: flex-end; }
		.wo-progress .wo-short { color: var(--text-on-red); margin-top: 8px; }
		.wo-progress .wo-open { display: inline-block; margin-top: 8px; }
	</style>`).appendTo("head");
};

frappe.ui.form.on("Work Order", {
	refresh(frm) {
		wo_styles();
		const field = frm.fields_dict.production_html;
		frm.toggle_display("production_tab", false);
		if (!field || frm.doc.docstatus !== 1) return;
		frappe
			.xcall("erpnext.manufacturing.flow.overview.order_progress", { work_order: frm.doc.name })
			.then((data) => {
				frm.toggle_display("production_tab", Boolean(data));
				if (!data) return;
				field.$wrapper.html(wo_progress_html(data));
				field.$wrapper.find(".wo-open").on("click", () => {
					frappe.route_options = { work_order: frm.doc.name };
					frappe.set_route("Form", "Process Route", data.route);
				});
			});
	},
});
