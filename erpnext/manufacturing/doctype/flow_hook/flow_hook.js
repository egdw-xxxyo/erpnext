frappe.ui.form.on("Flow Hook", {
	refresh(frm) {
		if (frm.is_new()) return;
		frappe
			.xcall("erpnext.manufacturing.flow.actions.routes_using", { hook: frm.doc.name })
			.then((routes) =>
				frm.set_intro(
					routes.length
						? `${__("Used in routes")}: ${routes
								.map(
									(r) =>
										`<a href="/desk/process-route/${encodeURIComponent(
											r
										)}">${frappe.utils.escape_html(r)}</a>`
								)
								.join(", ")}`
						: __("Not used in any route"),
					"blue"
				)
			);
	},
});
