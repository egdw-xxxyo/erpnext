const so_esc = (value) =>
	frappe.utils.escape_html(value === null || value === undefined ? "" : String(value));

const so_num = (value) => format_number(flt(value, 3), null, flt(value, 3) % 1 ? 1 : 0);

const so_pill = (label, value, style) =>
	value ? `<span class="indicator-pill ${style}">${so_esc(value)} ${label}</span>` : "";

const so_order_html = (o) => `
	<div class="so-order">
		<div class="so-head">
			<a href="/desk/work-order/${encodeURIComponent(o.name)}">${so_esc(o.name)}</a>
			<span>${so_esc(o.item_name || o.item_code)}</span>
			<span class="text-muted">${__("{0} of {1}", [so_num(o.produced_qty), so_num(o.qty)])}</span>
			<span class="text-muted">${so_esc(o.status_label)}</span>
		</div>
		<div class="so-stages">
			${o.stages.map((s) => so_pill(so_esc(s.stage_name), s.count, "blue")).join("")}
			${so_pill(__("in repair"), o.repair, "orange")}
			${so_pill(__("scrapped"), o.scrapped, "red")}
		</div>
	</div>`;

const so_routes = (orders) => [...new Set(orders.map((o) => o.route).filter(Boolean))];

const so_production_html = (orders) => `
	<div class="so-production">
		${orders.map(so_order_html).join("")}
		${so_routes(orders)
			.map(
				(route) =>
					`<a class="so-open small" data-route="${so_esc(route)}">${__(
						"Open the route overview for this sales order"
					)}: ${so_esc(route)} →</a>`
			)
			.join("")}
	</div>`;

const so_styles = () => {
	if (document.getElementById("so-progress-styles")) return;
	$(`<style id="so-progress-styles">
		.so-production .so-order { padding: 6px 0; border-bottom: 1px solid var(--border-color); }
		.so-production .so-head { display: flex; gap: 12px; flex-wrap: wrap; align-items: baseline; }
		.so-production .so-stages { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 4px; }
		.so-production .so-open { display: block; margin-top: 8px; }
	</style>`).appendTo("head");
};

frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		so_styles();
		const field = frm.fields_dict.production_html;
		frm.toggle_display("production_tab", false);
		if (!field || frm.doc.docstatus !== 1) return;
		frappe
			.xcall("erpnext.manufacturing.flow.overview.sales_order_progress", { sales_order: frm.doc.name })
			.then((orders) => {
				frm.toggle_display("production_tab", Boolean(orders?.length));
				if (!orders?.length) return;
				field.$wrapper.html(so_production_html(orders));
				field.$wrapper.find(".so-open").on("click", (e) => {
					frappe.route_options = { sales_order: frm.doc.name };
					frappe.set_route("Form", "Process Route", $(e.currentTarget).attr("data-route"));
				});
			});
	},
});
