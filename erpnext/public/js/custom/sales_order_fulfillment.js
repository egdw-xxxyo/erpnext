(() => {
	const api = "erpnext.selling.doctype.sales_order.fulfillment";
	const documents_api = "erpnext.selling.doctype.sales_order.list_cards";
	const dash = "—";
	const animations = new WeakMap();
	const labels = {
		production: () => __("Produced"),
		packing: () => __("Packed", null, "Sales Order Fulfilment"),
		shipping: () => __("Shipped", null, "Sales Order"),
		billing: () => __("Billed", null, "Sales Order Fulfilment"),
	};

	function text(value) {
		return frappe.utils.escape_html(String(value ?? dash));
	}

	function quantity(value) {
		return value == null
			? dash
			: format_number(value, null, 3).replace(/([.,]\d*?[1-9])0+$|[.,]0+$/, "$1");
	}

	function percentage(value) {
		return value == null ? dash : `${format_number(value, null, 1).replace(/[.,]0$/, "")}%`;
	}

	function metric(label, value, caption) {
		const numeric = value == null || value === "" ? NaN : Number(value);
		const progress = Number.isFinite(numeric) ? Math.max(0, Math.min(100, numeric)) : null;
		const description = text(caption ?? percentage(progress));
		return `<span class="sales-order-card-metric">
			<span class="sales-order-progress-caption"><span>${text(label)}</span><strong>${description}</strong></span>
			<progress max="100" value="${progress ?? 0}" aria-label="${text(label)}"
				aria-valuetext="${description}" ${progress == null ? "hidden" : ""}></progress>
		</span>`;
	}

	function packing_metric(summary) {
		return metric(
			labels.packing(),
			summary?.percent,
			summary ? `${quantity(summary.packed)} / ${quantity(summary.planned)}` : dash
		);
	}

	function reveal(panel, update) {
		const from = panel.getBoundingClientRect().height;
		animations.get(panel)?.cancel();
		update();
		const to = panel.getBoundingClientRect().height;
		if (from === to || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
		animations.set(
			panel,
			panel.animate(
				[
					{ height: `${from}px`, overflow: "hidden" },
					{ height: `${to}px`, overflow: "hidden" },
				],
				{ duration: 220, easing: "cubic-bezier(.2,.7,.3,1)" }
			)
		);
	}

	function link(doctype, name) {
		return `<a href="${text(frappe.utils.get_form_link(doctype, name))}">${text(name)}</a>`;
	}

	function money(value, currency) {
		return value == null || !currency ? dash : format_currency(value, currency, 2);
	}

	function payment_status(row) {
		const colors = { Paid: "green", "Partly Paid": "orange", Unpaid: "gray" };
		if (!row.payment_status) return text(row.status ? __(row.status) : dash);
		return `<span class="indicator-pill ${colors[row.payment_status] || "gray"}">${text(
			__(row.payment_status)
		)}</span>`;
	}

	function document_row(row, billing) {
		const date = row.posting_date ? frappe.datetime.str_to_user(row.posting_date) : dash;
		const values = billing
			? [money(row.grand_total, row.currency), money(row.outstanding_amount, row.currency)]
			: [quantity(row.total_qty)];
		return `<tr>
			<td>${link(billing ? "Sales Invoice" : "Delivery Note", row.name)}</td>
			<td>${text(date)}</td>
			<td>${billing ? payment_status(row) : text(row.status ? __(row.status) : dash)}</td>
			${values.map((value) => `<td class="text-right">${text(value)}</td>`).join("")}
			${
				billing
					? `<td>${
							(row.payments || []).map((name) => link("Payment Entry", name)).join("<br>") ||
							dash
					  }</td>`
					: ""
			}
		</tr>`;
	}

	function render_empty(section, restricted) {
		const message = document.createElement("p");
		message.className = "sales-order-fulfilment-empty";
		message.textContent = restricted ? __("Not permitted") : __("Nothing to show");
		section.replaceChildren(message);
	}

	function render_documents(section, kind, start, data) {
		const billing = kind === "billing";
		const rows = data?.rows || [];
		if (!start) {
			if (!rows.length) {
				render_empty(section, data?.restricted);
				return;
			}
			const headings = billing
				? [
						__("Document"),
						__("Posting Date"),
						__("Payment Status"),
						__("Grand Total"),
						__("Outstanding Amount"),
						__("Payments"),
				  ]
				: [__("Document"), __("Posting Date"), __("Status"), __("Total Quantity")];
			section.innerHTML = `<div class="sales-order-table-frame"><table class="table sales-order-card-documents"><thead><tr>
				${headings
					.map(
						(label, index) =>
							`<th scope="col"${
								index === 3 || (billing && index === 4) ? ' class="text-right"' : ""
							}>${text(label)}</th>`
					)
					.join("")}
				</tr></thead><tbody></tbody></table></div>`;
		}
		section.querySelector("[data-load-documents]")?.remove();
		section
			.querySelector("tbody")
			.insertAdjacentHTML("beforeend", rows.map((row) => document_row(row, billing)).join(""));
		if (data.next_start != null) action_button(section, data.next_start, __("Load more"));
	}

	function render_production(section, data) {
		if (!data?.rows?.length) {
			render_empty(section, data?.restricted);
			return;
		}
		section.innerHTML = `<ul class="sales-order-production-progress">${data.rows
			.map(({ item, uom, produced, planned, percent }) => {
				const caption =
					percent == null
						? __("Not applicable")
						: `${quantity(produced)} / ${quantity(planned)}${
								uom ? ` ${__(uom)}` : ""
						  } · ${percentage(percent)}`;
				return `<li>${metric(item, percent, caption)}</li>`;
			})
			.join("")}</ul>`;
	}

	function action_button(section, start, label) {
		section.querySelector("[data-load-documents]")?.remove();
		$('<button type="button" class="btn btn-default btn-sm">')
			.attr("data-load-documents", start)
			.text(label)
			.appendTo(section);
	}

	erpnext.sales_order_fulfillment = {
		labels,
		metric,
		packing_metric,
		reveal,
		render_empty,
		render_documents,
		render_production,
		action_button,
		get_production: (order) =>
			frappe.xcall(`${api}.get_production_details`, { order }, "GET", { silent: true }),
		get_progress_summaries: (orders) =>
			frappe.xcall(`${documents_api}.get_progress_summaries`, { orders }, "POST", { silent: true }),
		get_packing_summaries: (orders) =>
			frappe.xcall(`${documents_api}.get_packing_summaries`, { orders }, "POST", { silent: true }),
		get_documents: (order, kind, start) =>
			frappe.xcall(`${documents_api}.get_related_documents`, { order, kind, start }, "GET", {
				silent: true,
			}),
	};
})();
