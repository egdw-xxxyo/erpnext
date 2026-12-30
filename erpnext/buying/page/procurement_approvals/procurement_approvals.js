(() => {
	const api = "erpnext.buying.page.procurement_approvals.procurement_approvals";
	const approve_action = "Погодити";
	const filters = [
		["", __("All")],
		["Consolidated Purchase Order", __("Consolidated Orders")],
		["Payment Request", __("Requests for Payment")],
		["Recurring Purchase", __("Recurring Purchases")],
	];
	const decisions = [
		["Відхилити", __("Reject"), "reject"],
		["Повернути на доопрацювання", __("Return for Rework"), "rework"],
		[approve_action, __("Approve"), "approve"],
	];
	const history_filters = [
		["rejected", __("Rejected documents")],
		["rework", __("Documents for rework")],
		["approved", __("Approved documents")],
	];
	const statistics_views = [
		["overview", __("Overview")],
		["monthly", __("By month")],
	];
	const history_badges = { Відхилено: "rejected", "Потребує доопрацювання": "rework" };
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
	const value = (text) => escape(text == null || text === "" ? "—" : text);
	const money = (amount, currency) => value(amount == null ? null : format_currency(amount, currency, 2));
	const count = (number) => escape(format_number(number, null, 0));
	const chart_colors = [
		"var(--approval-chart-violet)",
		"var(--approval-chart-teal)",
		"var(--approval-chart-blue)",
	];
	const share = (number, total) => (total > 0 ? (100 * number) / total : 0);

	function time(timestamp, with_time = true) {
		if (!timestamp) return value(null);
		const datetime = frappe.datetime.convert_to_user_tz(timestamp, false);
		const format = frappe.datetime.get_user_date_fmt().toUpperCase() + (with_time ? " HH:mm" : "");
		return `<time datetime="${escape(datetime.format(with_time ? undefined : "YYYY-MM-DD"))}">${escape(
			datetime.format(format)
		)}</time>`;
	}

	function report_table(headers, rows) {
		return `<div class="procurement-approval-table procurement-approval-report">
			<table><thead><tr>${headers.map((label) => `<th scope="col">${escape(label)}</th>`).join("")}</tr></thead>
			<tbody>${rows.join("")}</tbody></table></div>`;
	}

	function amounts(entries) {
		return entries.length
			? entries
					.map(
						({ amount, currency }) =>
							`<span>${money(amount, currency)} ${escape(currency)}</span>`
					)
					.join("")
			: value(null);
	}

	function statistics_series(types) {
		return types.map((row, index) => ({
			...row,
			label: filters.find(([doctype]) => doctype === row.doctype)?.[1] || __(row.doctype),
			color: chart_colors[index],
		}));
	}

	function currency_picker(currencies, currency, attribute) {
		if (!currency) return "";
		if (currencies.length === 1) {
			return `<span class="procurement-approval-type">${escape(currency)}</span>`;
		}
		return `<label>${escape(__("Currency"))}<select class="form-control input-sm" ${attribute}>
			${currencies
				.map(
					(code) =>
						`<option value="${escape(code)}" ${code === currency ? "selected" : ""}>${escape(
							code
						)}</option>`
				)
				.join("")}
		</select></label>`;
	}

	function default_currency(currencies, selected) {
		return (
			[selected, frappe.boot?.sysdefaults?.currency].find((code) => currencies.includes(code)) ||
			currencies[0]
		);
	}

	function month_label(month, format = "long") {
		const lang = frappe.boot?.lang?.replaceAll("_", "-") || "en";
		return new Intl.DateTimeFormat(lang, { month: format, year: "numeric", timeZone: "UTC" }).format(
			new Date(`${month}-01T00:00:00Z`)
		);
	}

	function currency_amount(entries, currency) {
		return Number(entries.find((entry) => entry.currency === currency)?.amount || 0);
	}

	function year_navigation({ year, first_year, last_year }) {
		const previous = escape(__("Previous year"));
		const next = escape(__("Next year"));
		return `<div class="procurement-approval-month-year" role="group" aria-label="${escape(__("Year"))}">
			<button type="button" class="btn btn-default btn-sm" data-approval-year="${year - 1}"
				data-year-step="previous" aria-label="${previous}" title="${previous}" ${
			year <= first_year ? "disabled" : ""
		}>
				${frappe.utils.icon("chevron-left", "sm")}
			</button>
			<strong data-current-approval-year tabindex="-1">${year}</strong>
			<button type="button" class="btn btn-default btn-sm" data-approval-year="${year + 1}"
				data-year-step="next" aria-label="${next}" title="${next}" ${year >= last_year ? "disabled" : ""}>
				${frappe.utils.icon("chevron-right", "sm")}
			</button>
		</div>`;
	}

	function monthly_chart(months, selected_month, currency) {
		const totals = months.map((month) =>
			currency ? currency_amount(month.amounts, currency) : month.total
		);
		const max = Math.max(0, ...totals);
		const compact = new Intl.NumberFormat(frappe.boot?.lang?.replaceAll("_", "-") || "en", {
			notation: "compact",
			maximumFractionDigits: 1,
		});
		return months
			.map((month, index) => {
				const total = totals[index];
				const label = month_label(month.month);
				const exact = currency ? money(total, currency) : count(total);
				const segments = statistics_series(month.by_type)
					.map((type) => {
						const size = currency ? currency_amount(type.amounts, currency) : type.count;
						return size > 0
							? `<span class="procurement-approval-chart-segment" style="--series: ${
									type.color
							  }; --size: ${share(size, total)}%"></span>`
							: "";
					})
					.join("");
				return `<button type="button" class="procurement-approval-month" data-approval-month="${escape(
					month.month
				)}"
				aria-pressed="${month.month === selected_month}" title="${escape(label)} · ${exact}">
				<span class="procurement-approval-month-value">${total ? escape(compact.format(total)) : ""}</span>
				<span class="procurement-approval-month-slot" aria-hidden="true">
					<span class="procurement-approval-month-stack" style="--height: ${share(total, max)}%">${segments}</span>
				</span>
				<span class="procurement-approval-month-label">${escape(month_label(month.month, "short"))}</span>
			</button>`;
			})
			.join("");
	}

	function month_details(month) {
		const label = escape(month_label(month.month));
		const series = statistics_series(month.by_type);
		const approvers = month.by_approver || [];
		const details = month.total
			? `<ul class="procurement-approval-month-details">${series
					.map(
						(type) => `<li>
					<div><span class="procurement-approval-chart-dot" style="--series: ${type.color}" aria-hidden="true"></span>
						${escape(type.label)}</div>
					<strong>${count(type.count)}</strong>
					<div class="procurement-approval-amounts">${amounts(type.amounts)}</div>
				</li>`
					)
					.join("")}</ul>`
			: `<p class="text-muted">${escape(__("No recorded approvals."))}</p>`;
		return `<section class="procurement-approval-card procurement-approval-summary-section">
			<h2>${label}</h2>${details}
		</section>
		${approvers.length ? approver_chart(series, approvers) : ""}
		${month.total ? approver_breakdown(series, approvers) : ""}`;
	}

	function document_chart(types, total) {
		let start = 0;
		const segments = types
			.filter(({ count }) => count > 0)
			.map(({ count, color }) => {
				const end = start + share(count, total);
				const segment = `${color} ${start}% ${end}%`;
				start = end;
				return segment;
			});
		const ring = segments.length
			? `conic-gradient(${segments.join(", ")})`
			: "var(--approval-chart-track)";
		const legend = types
			.map(
				(type) => `<li>
					<span class="procurement-approval-chart-dot" style="--series: ${type.color}" aria-hidden="true"></span>
					<span>${escape(type.label)}</span>
					<strong>${count(type.count)}</strong>
				</li>`
			)
			.join("");
		return `<section class="procurement-approval-card procurement-approval-summary-section">
			<h2>${escape(__("Document breakdown"))}</h2>
			<div class="procurement-approval-donut-layout">
				<div class="procurement-approval-donut" style="--ring: ${ring}" aria-hidden="true">
					<div class="procurement-approval-donut-center"><strong>${count(total)}</strong>
						<span>${escape(__("Total"))}</span></div>
				</div>
				<ul class="procurement-approval-chart-legend">${legend}</ul>
			</div>
		</section>`;
	}

	function approver_chart(types, approvers) {
		const leaders = approvers.slice(0, 6);
		const max = Math.max(0, ...leaders.map((row) => row.total));
		const rows = leaders
			.map((row) => {
				const segments = types
					.filter(({ doctype }) => row.counts[doctype] > 0)
					.map(
						({ doctype, label, color }) => `<span class="procurement-approval-chart-segment"
							style="--series: ${color}; --size: ${share(row.counts[doctype], max)}%"
							title="${escape(label)} · ${count(row.counts[doctype])}"></span>`
					)
					.join("");
				return `<li class="procurement-approval-chart-row">
					<span class="procurement-approval-chart-label">${value(row.name)}</span>
					<span class="procurement-approval-chart-number">${count(row.total)}</span>
					<div class="procurement-approval-chart-track" aria-hidden="true">${segments}</div>
				</li>`;
			})
			.join("");
		return `<section class="procurement-approval-card procurement-approval-summary-section">
			<h2>${escape(__("Most active approvers"))}</h2>
			${
				rows
					? `<ol class="procurement-approval-chart-rows">${rows}</ol>`
					: `<p class="text-muted">${escape(__("No recorded approvals."))}</p>`
			}
		</section>`;
	}

	function approver_breakdown(types, approvers) {
		const table = approvers.length
			? report_table(
					[__("Approver"), ...types.map(({ doctype }) => __(doctype)), __("Total")],
					approvers.map(
						(row) => `<tr><th scope="row">${value(row.name)}</th>
							${types.map(({ doctype }) => `<td>${count(row.counts[doctype] || 0)}</td>`).join("")}
							<td>${count(row.total)}</td></tr>`
					)
			  )
			: `<p class="text-muted">${escape(__("No recorded approvals."))}</p>`;
		return `<section class="procurement-approval-card procurement-approval-summary-section">
			<h2>${escape(__("By approver"))}</h2>${table}
		</section>`;
	}

	function amount_chart_rows(types, currency) {
		if (!currency) return `<p class="text-muted">${escape(__("No approved amounts."))}</p>`;
		const rows = types.map((type) => ({
			...type,
			amount: Number(type.amounts.find((entry) => entry.currency === currency)?.amount ?? 0),
		}));
		const max = Math.max(0, ...rows.map(({ amount }) => amount));
		return `<ul class="procurement-approval-chart-rows">${rows
			.map(
				({ label, color, amount }) => `<li class="procurement-approval-chart-row">
					<span class="procurement-approval-chart-label">${escape(label)}</span>
					<span class="procurement-approval-chart-number">${money(amount, currency)}</span>
					<div class="procurement-approval-chart-track" aria-hidden="true">
						<span class="procurement-approval-chart-segment" style="--series: ${color}; --size: ${share(
					amount,
					max
				)}%"></span>
					</div>
				</li>`
			)
			.join("")}</ul>`;
	}

	function page_button(page, label, { icon, disabled = false, current = false } = {}) {
		return `<button type="button" class="btn btn-default btn-sm" data-history-page="${page}"
			aria-label="${escape(label)}" ${icon ? `title="${escape(label)}"` : ""} ${disabled ? "disabled" : ""}
			${current ? 'aria-current="page"' : ""}>${icon ? frappe.utils.icon(icon, "sm") : count(page)}</button>`;
	}

	function history_page_links(page, total_pages) {
		if (total_pages <= 1) return "";
		const first = Math.max(1, Math.min(page - 2, total_pages - 4));
		const last = Math.min(first + 4, total_pages);
		const pages = [
			...new Set([
				1,
				...Array.from({ length: last - first + 1 }, (_, index) => first + index),
				total_pages,
			]),
		];
		const numbers = pages
			.map((number, index) => {
				const separator =
					index > 0 && number - pages[index - 1] > 1 ? '<span aria-hidden="true">…</span>' : "";
				return (
					separator +
					page_button(number, __("Go to page {0}", [number]), { current: page === number })
				);
			})
			.join("");
		return `<nav class="procurement-approval-page-links" aria-label="${escape(__("Pagination"))}">
			${page_button(1, __("First page"), { icon: "chevrons-left", disabled: page === 1 })}
			${page_button(page - 1, __("Previous"), { icon: "chevron-left", disabled: page === 1 })}
			${numbers}
			${page_button(page + 1, __("Next"), { icon: "chevron-right", disabled: page === total_pages })}
			${page_button(total_pages, __("Last page"), { icon: "chevrons-right", disabled: page === total_pages })}
		</nav>`;
	}

	function history_pagination({ page, page_size, page_sizes, total, total_pages }) {
		const from = total ? (page - 1) * page_size + 1 : 0;
		const to = Math.min(total, page * page_size);
		const range = total
			? escape(
					__(
						"{0}–{1} of {2}",
						[from, to, total].map((number) => format_number(number, null, 0))
					)
			  )
			: "";
		const pages_label = total_pages ? escape(__("Page {0} of {1}", [page, total_pages])) : "";
		return `<div class="procurement-approval-pagination">
			<div class="procurement-approval-page-sizes" role="group" aria-label="${escape(__("Documents per page"))}">
				${page_sizes
					.map(
						(
							size
						) => `<button type="button" class="btn btn-default btn-sm" data-history-page-size="${size}"
							aria-pressed="${size === page_size}">${count(size)}</button>`
					)
					.join("")}
			</div>
			<div class="procurement-approval-page-summary" data-page-indicator tabindex="-1">
				<span>${range}</span>${pages_label ? `<span>${pages_label}</span>` : ""}
			</div>
			${history_page_links(page, total_pages)}
		</div>`;
	}

	function restore_workspace_sidebar() {
		const sidebar = frappe.app?.sidebar;
		const workspaces = frappe.boot?.workspace_sidebar_item;
		if (!sidebar || !workspaces) return;

		const key = "procurement_approvals_workspace";
		const has_menu = (title) => title && workspaces[title.toLowerCase()]?.items?.length;
		let previous;
		try {
			if (has_menu(sidebar.sidebar_title)) {
				sessionStorage.setItem(key, sidebar.sidebar_title);
				return;
			}
			previous = sessionStorage.getItem(key);
		} catch {
			if (has_menu(sidebar.sidebar_title)) return;
		}
		if (has_menu(previous)) sidebar.setup(previous);
		else sidebar.show_sidebar_for_module("Buying");
	}

	class ProcurementApprovals {
		constructor(wrapper) {
			const page = frappe.ui.make_app_page({
				parent: wrapper,
				title: __("Procurement Approvals"),
				single_column: true,
			});
			this.root = $('<div class="procurement-approvals">').appendTo(page.main);
			this.navigation = $('<nav class="procurement-approvals-navigation">')
				.attr("aria-label", __("Procurement Approvals"))
				.appendTo(this.root);
			for (const [view, label] of [
				["queue", __("Awaiting approval")],
				["history", __("History")],
				["statistics", __("Approval statistics")],
			]) {
				$('<button type="button" class="btn btn-default btn-sm">')
					.attr("data-approval-view", view)
					.text(label)
					.appendTo(this.navigation);
			}
			this.tabs = $(
				'<div class="form-tabs-list procurement-approvals-tabs"><ul class="nav form-tabs"></ul></div>'
			)
				.appendTo(this.root)
				.find(".form-tabs");
			this.content = $('<div class="procurement-approvals-results" aria-live="polite">').appendTo(
				this.root
			);
			this.cards = [];
			this.completed = false;
			this.filter = "";
			this.collapsed = new Set();
			this.full_items = new Map();
			this.busy = new Set();
			this.request = 0;
			this.view_request = 0;
			this.view = "queue";
			this.history_status = "approved";
			this.history_page = 1;
			this.statistics_view = "overview";
			this.monthly_metric = "count";
			this.root.on("click", "[data-approval-view]", (event) => {
				const view = event.currentTarget.dataset.approvalView;
				if (view === this.view) return;
				this.view = view;
				this.load_view();
			});
			this.root.on("click", "[data-history-status]", (event) => {
				const status = event.currentTarget.dataset.historyStatus;
				if (status === this.history_status) return;
				this.history_status = status;
				this.history_page = 1;
				this.load_view();
				this.tabs.find('[aria-pressed="true"]').trigger("focus");
			});
			this.root.on("click", "[data-statistics-view]", (event) => {
				const view = event.currentTarget.dataset.statisticsView;
				if (view === this.statistics_view) return;
				this.statistics_view = view;
				this.render_statistics(this.statistics_data);
				this.tabs.find('[aria-pressed="true"]').trigger("focus");
			});
			this.root.on("click", "[data-approval-year]", (event) => {
				const { approvalYear, yearStep } = event.currentTarget.dataset;
				this.statistics_year = Number(approvalYear);
				this.load_view({ focus_year: yearStep });
			});
			this.root.on("click", "[data-history-page]", (event) => {
				const page = Number(event.currentTarget.dataset.historyPage);
				if (page === this.history_page) return;
				this.history_page = page;
				this.load_view({ focus_history: ".procurement-approval-card, [data-page-indicator]" });
			});
			this.root.on("click", "[data-history-page-size]", (event) => {
				const size = Number(event.currentTarget.dataset.historyPageSize);
				if (size === this.history_page_size) return;
				this.history_page_size = size;
				this.history_page = 1;
				this.load_view({ focus_history: '[data-history-page-size][aria-pressed="true"]' });
			});
			this.root.on("click", "[data-filter]", (event) => {
				this.filter = event.currentTarget.dataset.filter;
				this.render();
				this.tabs.find('[aria-pressed="true"]').trigger("focus");
			});
			this.root.on("click", "[data-toggle-approval]", (event) => {
				this.toggle(event.currentTarget.dataset.toggleApproval);
			});
			this.root.on("click", "[data-toggle-items]", (event) => {
				this.toggle_items(event.currentTarget.dataset.toggleItems);
			});
			this.root.on("click", "[data-approval-link]", (event) => this.open_document(event));
			this.root.on("click", "[data-decision]", (event) => {
				const { approval, decision } = event.currentTarget.dataset;
				this.choose(approval, decision);
			});
			this.root.on("click", "[data-retry-approvals]", () => this.load_view());
		}

		async load_view({ focus_history, focus_year } = {}) {
			const request = ++this.view_request;
			const view = this.view;
			this.navigation.find("[data-approval-view]").each((_, button) => {
				$(button).attr("aria-pressed", button.dataset.approvalView === view);
			});
			if (view === "queue") {
				this.render();
				return this.refresh();
			}
			if (view === "history") {
				this.tabs.html(
					history_filters
						.map(([status, label]) => {
							const active = status === this.history_status;
							return `<li class="nav-item"><button type="button" class="nav-link${
								active ? " active" : ""
							}"
								data-history-status="${status}" aria-pressed="${active}">${escape(label)}</button></li>`;
						})
						.join("")
				);
			} else {
				this.tabs.empty();
			}
			const args = {};
			if (view === "history") {
				args.status = this.history_status;
				args.page = this.history_page;
				if (this.history_page_size) args.page_size = this.history_page_size;
			} else if (this.statistics_year != null) {
				args.year = this.statistics_year;
			}
			this.content.text(__("Loading..."));
			try {
				const result = await frappe.call({
					method: `${api}.${view === "history" ? "get_history" : "get_statistics"}`,
					args,
					type: "GET",
					silent: true,
				});
				if (request !== this.view_request) return;
				if (view === "history") {
					this.render_history(result.message);
					if (focus_history) {
						const target = this.content.find(focus_history).first();
						if (target.is("article")) target.attr("tabindex", "-1");
						target.trigger("focus");
					}
				} else {
					this.render_statistics(result.message);
					if (focus_year) {
						const button = this.content.find(
							`[data-year-step="${CSS.escape(focus_year)}"]:enabled`
						);
						(button.length ? button : this.content.find("[data-current-approval-year]")).trigger(
							"focus"
						);
					}
				}
			} catch {
				if (request === this.view_request) this.render_error();
			}
		}

		render_history(data) {
			const { cards, page, page_size } = data;
			this.history_page = page;
			this.history_page_size = page_size;
			const list = cards.length
				? cards.map((card) => this.render_card(card)).join("")
				: `<div class="procurement-approvals-empty">${escape(
						__("No documents in this section.")
				  )}</div>`;
			this.content.html(list + history_pagination(data));
		}

		render_statistics(data) {
			this.statistics_data = data;
			this.statistics_year = data.year;
			this.tabs.html(
				statistics_views
					.map(([view, label]) => {
						const active = view === this.statistics_view;
						return `<li class="nav-item"><button type="button" class="nav-link${
							active ? " active" : ""
						}"
					data-statistics-view="${view}" aria-pressed="${active}">${escape(label)}</button></li>`;
					})
					.join("")
			);
			if (this.statistics_view === "monthly") this.render_monthly_statistics(data);
			else this.render_statistics_overview(data);
		}

		render_statistics_overview(data) {
			const series = statistics_series(data.by_type);
			const currencies = data.amounts.map(({ currency }) => currency);
			const currency = default_currency(currencies, this.statistics_currency);
			const currency_control = currency_picker(currencies, currency, "data-approval-currency");
			const by_type = report_table(
				[__("Document Type"), __("Quantity"), __("Amount")],
				data.by_type.map(
					(row) => `<tr><th scope="row">${escape(__(row.doctype))}</th><td>${count(row.count)}</td>
						<td class="procurement-approval-amounts">${amounts(row.amounts)}</td></tr>`
				)
			);
			this.content.html(`
				<section class="procurement-approval-card procurement-approval-summary">
					<div><h2>${escape(__("Approved documents"))}</h2><strong>${count(data.total)}</strong></div>
					<div><h2>${escape(__("Total Amount"))}</h2><strong class="procurement-approval-amounts">
						${amounts(data.amounts)}</strong></div>
				</section>
				<div class="procurement-approval-charts">
					${document_chart(series, data.total)}
					${approver_chart(series, data.by_approver)}
					<section class="procurement-approval-card procurement-approval-summary-section procurement-approval-currency-chart">
						<header><h2>${escape(__("Approved amounts by document type"))}</h2>${currency_control}</header>
						<div data-approval-amount-bars>${amount_chart_rows(series, currency)}</div>
					</section>
				</div>
				<section class="procurement-approval-card procurement-approval-summary-section">
					<h2>${escape(__("By document type"))}</h2>${by_type}
				</section>
				${approver_breakdown(series, data.by_approver)}`);
			this.content.find("[data-approval-currency]").on("change", (event) => {
				this.statistics_currency = event.currentTarget.value;
				this.content
					.find("[data-approval-amount-bars]")
					.html(amount_chart_rows(series, this.statistics_currency));
			});
		}

		render_monthly_statistics(data, focus_selector) {
			const months = data.by_month || [];
			if (!months.length) {
				this.content.html(
					`<div class="procurement-approvals-empty">${escape(__("No recorded approvals."))}</div>`
				);
				return;
			}
			const selected =
				months.find(({ month }) => month === this.statistics_month) ||
				months.findLast(({ total }) => total > 0) ||
				months.at(-1);
			this.statistics_month = selected.month;
			const currencies = [
				...new Set(months.flatMap((month) => month.amounts.map(({ currency }) => currency))),
			].sort();
			const currency = default_currency(currencies, this.monthly_currency);
			const amount_view = Boolean(currency && this.monthly_metric === "amount");
			const metrics = [
				["count", __("Quantity")],
				["amount", __("Amount")],
			];
			const scroll_left = this.content.find(".procurement-approval-month-scroll")[0]?.scrollLeft;
			const legend = statistics_series(data.by_type)
				.map(
					({ color, label }) => `<li>
				<span class="procurement-approval-chart-dot" style="--series: ${color}" aria-hidden="true"></span>
				${escape(label)}</li>`
				)
				.join("");
			this.content.html(`
				<section class="procurement-approval-card procurement-approval-summary-section">
					<header class="procurement-approval-month-header">
						<h2>${escape(__("Approvals by month"))}</h2>
						<div class="procurement-approval-month-controls">
							${year_navigation(data)}
							<div class="procurement-approval-page-sizes" role="group" aria-label="${escape(__("Chart display"))}">
								${metrics
									.map(
										([
											metric,
											label,
										]) => `<button type="button" class="btn btn-default btn-sm"
									data-approval-month-metric="${metric}" aria-pressed="${metric === (amount_view ? "amount" : "count")}"
									${metric === "amount" && !currency ? "disabled" : ""}>${escape(label)}</button>`
									)
									.join("")}
							</div>
							${amount_view ? currency_picker(currencies, currency, "data-approval-month-currency") : ""}
						</div>
					</header>
					<ul class="procurement-approval-month-legend">${legend}</ul>
					<div class="procurement-approval-month-scroll">
						<div class="procurement-approval-month-plot">
							${monthly_chart(months, selected.month, amount_view ? currency : null)}
						</div>
					</div>
					${
						data.missing_approval_dates
							? `<p class="text-muted small">${escape(
									__("Documents without a recorded approval date ({0})", [
										format_number(data.missing_approval_dates, null, 0),
									])
							  )}</p>`
							: ""
					}
				</section>
				<div class="procurement-approvals-results" data-approval-month-details>
					${month_details(selected)}
				</div>`);
			const scroll = this.content.find(".procurement-approval-month-scroll")[0];
			const chosen = this.content.find('[data-approval-month][aria-pressed="true"]')[0];
			if (scroll_left != null) scroll.scrollLeft = scroll_left;
			else if (chosen)
				scroll.scrollLeft = chosen.offsetLeft - (scroll.clientWidth - chosen.offsetWidth) / 2;
			if (focus_selector) this.content.find(focus_selector).trigger("focus");
			this.content.find("[data-approval-month]").on("click", (event) => {
				const month = months.find((row) => row.month === event.currentTarget.dataset.approvalMonth);
				if (month.month === this.statistics_month) return;
				this.statistics_month = month.month;
				this.content.find("[data-approval-month]").attr("aria-pressed", "false");
				$(event.currentTarget).attr("aria-pressed", "true");
				this.content.find("[data-approval-month-details]").html(month_details(month));
			});
			this.content.find("[data-approval-month-metric]").on("click", (event) => {
				const metric = event.currentTarget.dataset.approvalMonthMetric;
				if (metric === this.monthly_metric) return;
				this.monthly_metric = metric;
				this.render_monthly_statistics(data, '[data-approval-month-metric][aria-pressed="true"]');
			});
			this.content.find("[data-approval-month-currency]").on("change", (event) => {
				this.monthly_currency = event.currentTarget.value;
				this.render_monthly_statistics(data, "[data-approval-month-currency]");
			});
		}

		render_error() {
			this.content.html(`<div class="procurement-approvals-empty">
				${escape(__("Could not load approvals."))}
				<button class="btn btn-default btn-sm" data-retry-approvals>${escape(__("Retry"))}</button>
			</div>`);
		}

		async refresh({ approved = false } = {}) {
			const request = ++this.request;
			this.completed = false;
			if (!this.cards.length && this.view === "queue") this.content.text(__("Loading..."));
			try {
				const result = await frappe.call({ method: `${api}.get_queue`, type: "GET" });
				if (request !== this.request) return;
				this.cards = result.message || [];
				this.completed = approved && this.cards.length === 0;
				this.full_items.clear();
				this.collapsed = new Set(
					this.cards
						.filter((card) => this.collapsed.has(card.approval))
						.map((card) => card.approval)
				);
				this.update_sidebar_count();
				this.render();
				if (this.completed && this.view === "queue")
					this.content.find(".procurement-approvals-home").trigger("focus");
			} catch {
				if (request === this.request && this.view === "queue") this.render_error();
			}
		}

		render() {
			if (this.view !== "queue") return;
			const focused_card = document.activeElement?.dataset?.toggleApproval;
			const focused_items = document.activeElement?.dataset?.toggleItems;
			const focused_tab = document.activeElement?.dataset?.filter !== undefined;
			const unseen = new Map();
			for (const card of this.cards) {
				if (card.unseen) unseen.set(card.doctype, (unseen.get(card.doctype) || 0) + 1);
			}
			this.tabs.html(
				filters
					.map(([doctype, label]) => {
						const count = doctype
							? unseen.get(doctype)
							: [...unseen.values()].reduce((a, b) => a + b, 0);
						const active = doctype === this.filter;
						return `<li class="nav-item"><button type="button" class="nav-link${
							active ? " active" : ""
						}"
							data-filter="${escape(doctype)}" aria-pressed="${active}">${escape(label)}${
							count ? `<span class="procurement-approvals-count">${count}</span>` : ""
						}</button></li>`;
					})
					.join("")
			);
			const visible = this.cards.filter((card) => !this.filter || card.doctype === this.filter);
			this.content.html(
				visible.length ? visible.map((card) => this.render_card(card)).join("") : this.render_empty()
			);
			if (focused_card)
				this.root.find(`[data-toggle-approval="${CSS.escape(focused_card)}"]`).trigger("focus");
			if (focused_items)
				this.content.find(`[data-toggle-items="${CSS.escape(focused_items)}"]`).trigger("focus");
			if (focused_tab) this.tabs.find('[aria-pressed="true"]').trigger("focus");
		}

		render_empty() {
			if (!this.completed) {
				return `<div class="procurement-approvals-empty">${escape(__("Nothing to approve"))}</div>`;
			}
			return `<div class="procurement-approvals-empty procurement-approvals-completed">
				<span class="procurement-approvals-celebration" aria-hidden="true">🎉</span>
				<h2>${escape(__("All approvals are complete!"))}</h2>
				<p>${escape(__("Your approval queue is empty."))}</p>
				<a class="btn btn-primary btn-sm procurement-approvals-home" href="/desk">
					${escape(__("Go to Home"))}
				</a>
			</div>`;
		}

		render_card(card) {
			const historical = Boolean(card.activity);
			const badge = historical
				? `<span class="procurement-approval-new" data-history-badge="${
						history_badges[card.state] || ""
				  }">${escape(__(card.state))}</span>`
				: "";
			const id = escape(card.approval);
			const expanded = !this.collapsed.has(card.approval);
			const is_busy = this.busy.has(card.approval);
			const link = escape(frappe.utils.get_form_link(card.doctype, card.name));
			const details_id = `procurement-approval-items-${id}`;
			const buttons = decisions
				.map(([action, label, style]) => {
					const disabled = is_busy || !card.actions.includes(action);
					return `<button type="button" class="btn btn-sm procurement-approval-${style}" data-approval="${id}"
						data-decision="${escape(action)}" ${disabled ? "disabled" : ""}>${escape(label)}</button>`;
				})
				.join("");
			return `<article class="procurement-approval-card">
				<div class="procurement-approval-header">
					<div class="procurement-approval-reference">
						<span class="procurement-approval-type">${escape(__(card.doctype))}</span>
						<a href="${link}" ${historical ? "" : `data-approval-link="${id}"`}>${escape(card.name)}</a>
						${card.unseen ? `<span class="procurement-approval-new">${escape(__("New to review"))}</span>` : ""}
						${badge}
					</div>
					<strong class="procurement-approval-total">${money(card.total, card.currency)}</strong>
					${
						historical
							? ""
							: `<button type="button" class="procurement-approval-toggle" data-toggle-approval="${id}"
						aria-expanded="${expanded}" aria-controls="${details_id}" aria-label="${escape(__("Items"))}">
						${frappe.utils.icon("chevron-down", "sm")}
					</button>`
					}
				</div>
				<dl class="procurement-approval-facts">
					<div><dt>${escape(__("Initiator"))}</dt><dd>${value(card.initiator)}</dd></div>
					<div><dt>${escape(__("Lead Buyer"))}</dt><dd>${value(card.buyer)}</dd></div>
					<div><dt>${escape(__(card.doctype === "Recurring Purchase" ? "Notes" : "Order Justification"))}</dt>
						<dd class="procurement-approval-justification">${value(card.justification)}</dd></div>
				</dl>
				${
					historical
						? this.render_activity(card.activity)
						: `<div class="procurement-approval-items" id="${details_id}" ${
								expanded ? "" : "hidden"
						  }>
					${expanded ? this.render_items(card) : ""}
				</div>
				<div class="procurement-approval-footer">
					<span class="procurement-approval-created">${escape(__("Created"))} ${time(card.creation, false)}</span>
					<span class="procurement-approval-created">${escape(__("Received for approval"))} ${time(
								card.queued_at
						  )}</span>
					<div class="procurement-approval-decisions">${buttons}</div>
				</div>`
				}
			</article>`;
		}

		render_activity(activity) {
			const rows = activity
				.map((event) => {
					const states = [event.stage, event.state]
						.filter(Boolean)
						.map((state) => escape(__(state)));
					const result = event.approved && !event.state ? ` · ${escape(__("Approved"))}` : "";
					return `<li><span>${states.join(" → ")}${result}</span><strong>${value(
						event.actor
					)}</strong>
						<span class="procurement-approval-created">${time(event.at)}</span></li>`;
				})
				.join("");
			return `<section class="procurement-approval-activity">
				<h3>${escape(__("Approval stages"))}</h3>
				${rows ? `<ol>${rows}</ol>` : `<p class="text-muted">${escape(__("No recorded approval stages."))}</p>`}
			</section>`;
		}

		render_items(card) {
			const full = this.full_items.get(card.approval);
			const detail = full?.rows ? full : card.preview;
			const expanded = Boolean(full?.rows);
			if (!detail.rows.length) return `<p class="text-muted">${escape(__("No items to display"))}</p>`;
			const headers = [__("Item"), __("Supplier"), __("Qty"), __("Unit Price"), __("Amount")];
			const rows_id = `procurement-approval-rows-${escape(card.approval)}`;
			const rows = detail.rows.map(
				(row) => `<tr>
				<td>${value(row.item)}</td><td>${value(row.supplier)}</td>
				<td>${value(row.qty)} ${escape(row.uom)}</td>
				<td>${money(row.rate, detail.currency)}</td><td>${money(row.amount, detail.currency)}</td>
			</tr>`
			);
			const toggle_label = full?.loading
				? __("Loading...")
				: expanded
				? __("Show less")
				: __("View all items ({0})", [card.preview.row_count]);
			const toggle =
				expanded || card.preview.row_count > card.preview.rows.length
					? `<div class="procurement-approval-items-footer">
						${full?.failed ? `<span class="text-muted">${escape(__("Could not load approval items."))}</span>` : ""}
						<button type="button" class="btn btn-sm procurement-approval-items-toggle"
							data-toggle-items="${escape(card.approval)}" aria-expanded="${expanded}"
							aria-controls="${rows_id}" aria-disabled="${Boolean(full?.loading)}">
							${escape(toggle_label)}${frappe.utils.icon("chevron-down", "sm")}
						</button>
					</div>`
					: "";
			return `<div class="procurement-approval-table">
				<table aria-label="${escape(__("Items"))}"><thead><tr>${headers
				.map((label) => `<th scope="col">${escape(label)}</th>`)
				.join("")}</tr></thead>
				<tbody id="${rows_id}">${rows.join("")}</tbody></table></div>${toggle}`;
		}

		toggle(approval) {
			if (this.collapsed.delete(approval)) {
				this.mark_viewed(approval);
			} else {
				this.collapsed.add(approval);
			}
			this.render();
			this.root.find(`[data-toggle-approval="${CSS.escape(approval)}"]`).trigger("focus");
		}

		async toggle_items(approval) {
			const detail = this.full_items.get(approval);
			if (detail?.loading) return;
			if (detail?.rows) {
				this.full_items.delete(approval);
				this.render();
				return;
			}
			const request = this.request;
			this.full_items.set(approval, { loading: true });
			this.render();
			try {
				const response = await frappe.call({
					method: `${api}.view_approval`,
					args: { approval },
					silent: true,
				});
				if (request !== this.request) return;
				this.full_items.set(approval, response.message);
				this.set_viewed(approval);
			} catch {
				if (request !== this.request) return;
				this.full_items.set(approval, { failed: true });
			}
			this.render();
		}

		update_sidebar_count() {
			erpnext.set_procurement_approvals_count?.(this.cards.filter((card) => card.unseen).length);
		}

		set_viewed(approval) {
			const card = this.cards.find((candidate) => candidate.approval === approval);
			if (!card?.unseen) return;
			card.unseen = false;
			this.update_sidebar_count();
		}

		async mark_viewed(approval) {
			if (!this.cards.some((card) => card.approval === approval && card.unseen)) return;
			try {
				await frappe.call({
					method: `${api}.view_approval`,
					args: { approval, with_items: 0 },
					silent: true,
				});
				this.set_viewed(approval);
				this.render();
			} catch {
				// The approval may have been resolved since the list was loaded.
			}
		}

		async open_document(event) {
			const card = this.cards.find(
				(candidate) => candidate.approval === event.currentTarget.dataset.approvalLink
			);
			if (!card) return;
			const new_tab = event.ctrlKey || event.metaKey || event.shiftKey;
			if (!new_tab) event.preventDefault();
			await this.mark_viewed(card.approval);
			if (!new_tab) frappe.set_route("Form", card.doctype, card.name);
		}

		choose(approval, action) {
			if (this.busy.has(approval)) return;
			const entry = decisions.find(([key]) => key === action);
			if (!entry) return;
			if (action === approve_action) {
				this.decide(approval, action);
				return;
			}
			const dialog = new frappe.ui.Dialog({
				title: entry[1],
				fields: [{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }],
				primary_action_label: entry[1],
				primary_action: async ({ reason }) => {
					dialog.disable_primary_action();
					try {
						if (await this.decide(approval, action, reason)) dialog.hide();
					} finally {
						dialog.enable_primary_action();
					}
				},
			});
			dialog.show();
		}

		async decide(approval, action, reason) {
			if (this.busy.has(approval)) return false;
			this.busy.add(approval);
			this.render();
			let saved = false;
			try {
				await frappe.call({ method: `${api}.decide`, args: { approval, action, reason } });
				saved = true;
			} catch {
				return false;
			} finally {
				this.busy.delete(approval);
				await this.refresh({ approved: saved && action === approve_action });
			}
			if (!this.completed) frappe.show_alert({ message: __("Decision recorded"), indicator: "green" });
			return true;
		}
	}

	frappe.pages["procurement-approvals"].on_page_load = (wrapper) => {
		wrapper.procurement_approvals = new ProcurementApprovals(wrapper);
	};
	frappe.pages["procurement-approvals"].on_page_show = (wrapper) => {
		restore_workspace_sidebar();
		wrapper.procurement_approvals.load_view();
	};
})();
