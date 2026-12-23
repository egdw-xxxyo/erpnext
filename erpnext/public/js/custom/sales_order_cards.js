(() => {
	const doctype = "Sales Order";
	const view = "Ordercards";
	const route = "ordercards";
	const api = "erpnext.selling.doctype.sales_order.list_cards";
	const escape = frappe.utils.escape_html;
	const dash = "—";

	frappe.router.list_views_route[route] = view;

	const setup_views = frappe.views.ListViewSelect.prototype.setup_views;
	frappe.views.ListViewSelect.prototype.setup_views = function () {
		const cards_active = this.doctype === doctype && this.list_view.view_name === view;
		if (cards_active) this.current_view = view;
		setup_views.call(this);
		if (this.doctype !== doctype) return;

		const label = __("Card View", null, "Sales Order");
		if (cards_active) {
			this.parent.prev("button").find(".custom-btn-group-label").text(label);
		} else {
			this.label_map[view] = label;
			this.add_view_to_menu(view, () => this.set_route(route));
		}
	};

	function text(value) {
		return escape(String(value ?? dash));
	}

	function date(value) {
		return value ? frappe.datetime.str_to_user(value) : dash;
	}

	function currency(value, code) {
		if (value == null || value === "") return dash;
		return Number.isFinite(Number(value)) ? format_currency(Number(value), code, 2) : value;
	}

	function detail(label, value) {
		return `<div><dt>${text(label)}</dt><dd>${text(value || dash)}</dd></div>`;
	}

	function metric(label, value, caption) {
		const progress = value == null ? "" : Math.max(0, Math.min(100, Number(value)));
		return `<div class="sales-order-card-metric">
			<div class="sales-order-progress-caption"><span>${text(label)}</span><strong>${text(caption)}</strong></div>
			<progress max="100" value="${progress === "" ? 0 : progress}" aria-label="${text(
			label
		)}" aria-valuetext="${text(caption)}" ${progress === "" ? "hidden" : ""}></progress>
		</div>`;
	}

	function percent_metric(label, value) {
		const amount = value == null || value === "" ? NaN : Number(value);
		return Number.isFinite(amount)
			? metric(label, amount, `${format_number(amount, null, 1).replace(/[.,]0$/, "")}%`)
			: metric(label, null, dash);
	}

	function item_card(item, code) {
		const title = item.item_name || item.item_code || dash;
		const item_code = item.item_code && item.item_code !== title ? item.item_code : "";
		const qty = item.qty == null ? dash : `${item.qty}${item.uom ? ` ${item.uom}` : ""}`;
		const attributes = item.attributes.map(({ label, value }) => detail(label, String(value))).join("");
		return `<article class="sales-order-item-card">
			<div class="sales-order-item-card-heading">
				<div><strong>${text(title)}</strong>${item_code ? `<small>${text(item_code)}</small>` : ""}</div>
				<dl class="sales-order-item-totals">
					${detail(__("Qty"), qty)}
					${detail(__("Rate"), currency(item.rate, code))}
					${detail(__("Amount"), currency(item.amount, code))}
				</dl>
			</div>
			${attributes ? `<dl class="sales-order-item-attributes">${attributes}</dl>` : ""}
		</article>`;
	}

	frappe.views[view + "View"] = class SalesOrderCardsView extends frappe.views.ListView {
		get view_name() {
			return view;
		}

		check_permissions() {
			if (this.doctype !== doctype) frappe.throw(__("Not permitted"));
			super.check_permissions();
		}

		async set_fields() {
			await super.set_fields();
			for (const fieldname of ["title", "customer", "military_unit", "grand_total", "creation"]) {
				const field = frappe.meta.get_docfield(doctype, fieldname);
				if (field && frappe.perm.has_perm(doctype, field.permlevel, "read"))
					this._add_field(fieldname);
			}
		}

		setup_page() {
			super.setup_page();
			this.page.wrapper.addClass("sales-order-cards-page");
		}

		setup_view() {
			super.setup_view();
			this.$result[0].addEventListener(
				"toggle",
				(event) => {
					const panel = event.target;
					if (panel.matches(".sales-order-card-items[open]")) this.load_items(panel);
				},
				true
			);
			this.$result.on("click", "[data-retry-items]", (event) => {
				this.load_items(event.currentTarget.closest("details"));
			});
		}

		get_header_html() {
			return this.get_header_html_skeleton(
				`<label class="level-item sales-order-cards-select-all">
					<input class="list-header-checkbox list-check-all" type="checkbox">
					<span>${text(__("Select All"))}</span>
				</label>`,
				'<span class="list-count"></span>'
			);
		}

		render_list() {
			const open = new Set(
				Array.from(
					this.$result[0].querySelectorAll(".sales-order-card-items[open]"),
					(panel) => panel.closest("article").dataset.order
				)
			);
			this.packing_observer?.disconnect();
			this.$result
				.children(".list-row-container")
				.filter((_, row) => !row.querySelector("header"))
				.remove();
			this.parent.page.main.parent().addClass("list-view");
			this.render_header();
			this.$result.append(
				this.data.map((order) => this.get_list_row_html(order, open.has(order.name))).join("")
			);
			this.observe_packing();
		}

		get_list_row_html(order, open = false) {
			const title = order.title || order.name;
			const creation = order.creation
				? frappe.datetime.convert_to_user_tz(order.creation, false).format("YYYY-MM-DD")
				: null;
			const metrics = `<div class="sales-order-progress sales-order-progress-metrics">
				${percent_metric(__("Billed"), order.per_billed)}
				<div data-packing>${metric(__("Packing", null, "Sales Order"), null, dash)}</div>
				${
					Number(order.skip_delivery_note)
						? ""
						: percent_metric(__("Shipped", null, "Sales Order"), order.per_delivered)
				}
			</div>`;
			return `<article class="list-row-container sales-order-card" tabindex="0"
				data-order="${text(order.name)}" data-currency="${text(order.currency || "")}">
				<div class="sales-order-card-heading">
					<input class="list-row-checkbox" type="checkbox" data-name="${text(encodeURIComponent(order.name))}"
						aria-label="${text(__("Select {0}", [order.name]))}">
					<div class="list-subject">
						<a class="sales-order-card-title" href="${text(this.get_form_link(order))}">${text(title)}</a>
						${title !== order.name ? `<small>${text(order.name)}</small>` : ""}
					</div>
					${this.get_indicator_html(order)}
				</div>
				<dl class="sales-order-card-details">
					${detail(__("Customer"), order.customer_name || order.customer)}
					${detail(__("Military Unit"), order.military_unit)}
					${detail(__("Created On"), date(creation))}
					${detail(__("Delivery Date"), date(order.delivery_date))}
					${detail(__("Grand Total"), currency(order.grand_total, order.currency))}
				</dl>
				${Number(order.docstatus) === 1 ? metrics : ""}
				<details class="sales-order-card-items" ${open ? "open" : ""}>
					<summary>
						<span class="sales-order-card-items-label">
							<span>${text(__("Items"))}</span>${frappe.utils.icon("es-line-down", "sm")}
						</span>
					</summary>
					<div class="sales-order-card-items-content"></div>
				</details>
			</article>`;
		}

		observe_packing() {
			const placeholders = this.$result[0].querySelectorAll("[data-packing]");
			const observer = new IntersectionObserver(
				(entries) => {
					if (this.packing_observer !== observer) return;
					const visible = entries
						.filter((entry) => entry.isIntersecting)
						.map((entry) => entry.target);
					for (const target of visible) observer.unobserve(target);
					for (let start = 0; start < visible.length; start += 100) {
						this.load_packing(visible.slice(start, start + 100));
					}
				},
				{ root: this.$result.closest(".result-container")[0], rootMargin: "150px 0px" }
			);
			this.packing_observer = observer;
			for (const placeholder of placeholders) observer.observe(placeholder);
		}

		async load_packing(placeholders) {
			const label = __("Packing", null, "Sales Order");
			const orders = placeholders.map((node) => node.closest("article").dataset.order);
			try {
				const summaries = await frappe.xcall(`${api}.get_packing_summaries`, { orders }, "POST", {
					silent: true,
				});
				placeholders.forEach((node, index) => {
					const sum = summaries?.[orders[index]];
					if (node.isConnected && sum) {
						node.innerHTML = metric(label, sum.percent, `${sum.packed} / ${sum.planned}`);
					}
				});
			} catch {
				for (const node of placeholders) {
					if (node.isConnected)
						node.innerHTML = metric(label, null, __("Unavailable", null, "Sales Order"));
				}
			}
		}

		async load_items(panel) {
			if (panel.dataset.loaded || panel.getAttribute("aria-busy") === "true") return;
			const { order, currency } = panel.closest("article").dataset;
			const content = panel.querySelector(".sales-order-card-items-content");
			panel.setAttribute("aria-busy", "true");
			content.textContent = __("Loading...");
			try {
				const items = await frappe.xcall(`${api}.get_items`, { order });
				content.innerHTML = items.length
					? items.map((item) => item_card(item, currency)).join("")
					: `<div class="text-muted">${text(__("Nothing to show"))}</div>`;
				panel.dataset.loaded = "true";
			} catch {
				content.innerHTML = `<button type="button" class="btn btn-default btn-sm" data-retry-items>${text(
					__("Retry")
				)}</button>`;
			} finally {
				panel.removeAttribute("aria-busy");
			}
		}
	};
})();
