(() => {
	const stages = [
		{
			stage: "Awaiting Review Request",
			label: () => __("Order Submitted"),
			icon: "file-text",
			color: "gray",
		},
		{ stage: "Department Review", label: () => __("Department Review"), icon: "search", color: "orange" },
		{ stage: "In Production", label: () => __("In Production"), icon: "factory", color: "blue" },
		{
			stage: "Ready for Packing and Invoicing",
			label: () => __("Ready for Packing"),
			icon: "package",
			color: "purple",
		},
		{
			stage: "Fulfilment Complete",
			label: () => __("Fulfilment Complete"),
			icon: "flag",
			color: "green",
		},
	];
	const actions = {
		"Awaiting Review Request": () => __("Send for Department Review"),
		"Department Review": () => __("Approve"),
		"In Production": () => __("Confirm Readiness"),
	};

	function get_indicator(doc, stage = doc.__onload?.production_route?.stage || doc.production_route_stage) {
		if (Number(doc.docstatus) !== 1 || ["Closed", "On Hold"].includes(doc.status)) return;
		const step = stages.find((entry) => entry.stage === stage);
		if (step) return [__(step.stage), step.color];
	}

	function get_action(frm) {
		const doc = frm.doc;
		const route = doc.__onload?.production_route;
		const label = actions[route?.stage];
		if (!route?.can_advance || !label) return;

		return {
			label: label(),
			async run() {
				if (frm.doc !== doc || frm.is_dirty()) return;
				await frappe.call({
					method: "erpnext.selling.doctype.sales_order.production_route.advance",
					args: { sales_order: doc.name, stage: route.stage },
					freeze: true,
				});
				if (frm.doc === doc) await frm.reload_doc();
			},
		};
	}

	function render(frm, header) {
		const panel = frm.fields_dict.production_route_panel?.$wrapper;
		const inline = Boolean(header?.length);
		const parent = inline ? header : panel;
		const route = frm.doc.__onload?.production_route;
		panel?.empty();
		header?.children(".sales-order-production-route-inline").remove();
		if (!parent?.length || !route) return;
		const current = stages.findIndex(({ stage }) => stage === route.stage);
		if (current < 0) return;

		const cancelled = Number(frm.doc.docstatus) === 2;
		const section = $('<section class="sales-order-production-route">')
			.attr("aria-label", __("Production Route"))
			.toggleClass("sales-order-production-route-inline", inline)
			.appendTo(parent);
		if (!inline) {
			const heading = $('<div class="sales-order-production-route-header">').appendTo(section);
			$("<h3>").text(__("Production Route")).appendTo(heading);
			$(`<span class="indicator-pill ${cancelled ? "red" : stages[current].color}">`)
				.text(cancelled ? __("Cancelled") : __(route.stage))
				.appendTo(heading);
		}

		const steps = $("<ol>").appendTo(section);
		stages.forEach(({ stage, label, icon, color }, index) => {
			const { name, at } = route.steps[index] || {};
			const active = index === current && !cancelled;
			const complete = index < current || (active && (index === 0 || index === stages.length - 1));
			const step = $('<li class="sales-order-production-route-step">')
				.attr("data-tone", color)
				.appendTo(steps);
			step.toggleClass("is-complete", complete).toggleClass("is-current", active);
			if (active) step.attr("aria-current", "step");
			$('<span class="sales-order-production-route-step-icon" aria-hidden="true">')
				.html(frappe.utils.icon(icon, "sm"))
				.appendTo(step);
			const content = $('<div class="sales-order-production-route-step-content">').appendTo(step);
			$("<strong>").attr("title", __(stage)).text(label()).appendTo(content);
			if (complete) $('<span class="sr-only">').text(__("Completed")).appendTo(content);

			const date = at ? frappe.datetime.str_to_user(at) : "";
			if (name || date) {
				$('<div class="sales-order-production-route-step-meta">')
					.attr("title", [name, date].filter(Boolean).join(" · "))
					.text(name || date)
					.appendTo(content);
				if (name && date) $('<span class="sr-only">').text(date).appendTo(content);
			}
		});

		if (cancelled) return;
		const footer = $('<div class="sales-order-production-route-footer">').appendTo(section);
		if (route.requested.at) {
			$('<span class="text-muted">')
				.text(
					__("Sent for review by {0} on {1}", [
						route.requested.name,
						frappe.datetime.str_to_user(route.requested.at),
					])
				)
				.appendTo(footer);
		}
		if (route.returned?.at) {
			$('<span class="text-muted">')
				.text(__("Returned to production on {0}", [frappe.datetime.str_to_user(route.returned.at)]))
				.appendTo(footer);
		}
		if (!footer.text().trim()) footer.remove();
	}

	erpnext.sales_order_production_route = { render, get_indicator, get_action };
})();
