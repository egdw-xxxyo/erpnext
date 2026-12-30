(() => {
	const doctype = "Sales Order";
	const view = "Ordercards";
	const route = "ordercards";
	const api = "erpnext.selling.doctype.sales_order.list_cards";
	const escape = frappe.utils.escape_html;
	const dash = "—";
	const fulfillment = erpnext.sales_order_fulfillment;
	const { labels, metric, reveal } = fulfillment;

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

	function metric_button(kind, markup, panel_id) {
		return `<button type="button" class="sales-order-card-metric-button" data-detail="${kind}"
			aria-expanded="false" aria-controls="${text(panel_id)}">${markup}</button>`;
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
			for (const fieldname of [
				"title",
				"customer",
				"military_unit",
				"grand_total",
				"creation",
				"production_route_stage",
			]) {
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
			this.$result.on("click", "[data-detail]", (event) => this.toggle_detail(event.currentTarget));
			this.$result.on("click", "[data-toggle-items]", (event) =>
				this.toggle_items(event.currentTarget)
			);
			this.$result.on("click", "[data-retry-items]", (event) => {
				this.load_items(event.currentTarget.closest(".sales-order-card-reveal"));
			});
			this.$result.on("click", "[data-load-documents]", (event) => {
				const button = event.currentTarget;
				this.load_detail(
					button.closest("[data-detail-section]"),
					Number(button.dataset.loadDocuments)
				);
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
			const opened = new Map();
			for (const button of this.$result[0].querySelectorAll(
				"[data-detail][aria-expanded='true'], [data-toggle-items][aria-expanded='true']"
			)) {
				const { order } = button.closest("[data-order]").dataset;
				opened.set(order, [...(opened.get(order) || []), button.dataset.detail || "items"]);
			}
			this.progress_observer?.disconnect();
			this.$result
				.children(".list-row-container")
				.filter((_, row) => !row.querySelector("header"))
				.remove();
			this.parent.page.main.parent().addClass("list-view");
			this.render_header();
			this.$result.append(this.data.map((order) => this.get_list_row_html(order)).join(""));
			for (const card of this.$result[0].querySelectorAll("[data-order]")) {
				for (const kind of opened.get(card.dataset.order) || []) {
					const button = card.querySelector(
						kind === "items" ? "[data-toggle-items]" : `[data-detail="${kind}"]`
					);
					if (button) {
						if (kind === "items") this.toggle_items(button, false);
						else this.toggle_detail(button, false);
					}
				}
			}
			this.observe_progress();
		}

		get_list_row_html(order) {
			const title = order.title || order.name;
			const creation = order.creation
				? frappe.datetime.convert_to_user_tz(order.creation, false).format("YYYY-MM-DD")
				: null;
			const id = `sales-order-card-${encodeURIComponent(order.name)}`;
			const details_id = `${id}-progress`;
			const items_id = `${id}-items`;
			const values = { shipping: order.per_delivered, billing: order.per_billed };
			const metrics = `<div class="sales-order-progress sales-order-progress-metrics">${Object.keys(
				labels
			)
				.map((kind) => metric_button(kind, metric(labels[kind](), values[kind]), details_id))
				.join("")}</div>`;
			return `<article class="list-row-container sales-order-card" tabindex="0"
				data-order="${text(order.name)}" data-currency="${text(order.currency || "")}">
				<div class="sales-order-card-heading">
					<input class="list-row-checkbox" type="checkbox" data-name="${text(encodeURIComponent(order.name))}"
						aria-label="${text(__("Select {0}", [order.name]))}">
					<div class="list-subject">
						<a class="sales-order-card-title" href="${text(this.get_form_link(order))}">${text(title)}</a>
						${title !== order.name ? `<small>${text(order.name)}</small>` : ""}
					</div>
					<div data-order-indicator>${this.order_indicator(order)}</div>
				</div>
				<dl class="sales-order-card-details">
					${detail(__("Customer"), order.customer_name || order.customer)}
					${detail(__("Military Unit"), order.military_unit)}
					${detail(__("Created On"), date(creation))}
					${detail(__("Delivery Date"), date(order.delivery_date))}
					${detail(__("Grand Total"), currency(order.grand_total, order.currency))}
				</dl>
				${
					Number(order.docstatus) === 1
						? `<div>${metrics}
					<div id="${text(details_id)}" class="sales-order-card-reveal" data-progress-panel inert></div>
				</div>`
						: ""
				}
				<div class="sales-order-card-items">
					<button type="button" data-toggle-items aria-expanded="false" aria-controls="${text(items_id)}">
						<span class="sales-order-card-items-label">
							<span>${text(__("Items"))}</span>${frappe.utils.icon("es-line-down", "sm")}
						</span>
					</button>
					<div id="${text(items_id)}" class="sales-order-card-reveal" data-items-panel inert>
						<div class="sales-order-card-items-content"></div>
					</div>
				</div>
			</article>`;
		}

		order_indicator(order, stage) {
			const value = erpnext.sales_order_production_route?.get_indicator(order, stage);
			return value
				? `<span class="indicator-pill ${text(value[1])}">${text(value[0])}</span>`
				: this.get_indicator_html(order);
		}

		observe_progress() {
			const cards = this.$result[0].querySelectorAll("[data-order]:has([data-progress-panel])");
			const observer = new IntersectionObserver(
				(entries) => {
					if (this.progress_observer !== observer) return;
					const visible = entries
						.filter((entry) => entry.isIntersecting && entry.target.isConnected)
						.map((entry) => entry.target);
					for (const target of visible) observer.unobserve(target);
					for (let start = 0; start < visible.length; start += 100) {
						const batch = visible.slice(start, start + 100);
						this.load_progress(batch);
						this.load_completion(batch);
					}
				},
				{ root: this.$result.closest(".result-container")[0], rootMargin: "150px 0px" }
			);
			this.progress_observer = observer;
			for (const card of cards) observer.observe(card);
		}

		async load_completion(cards) {
			const by_name = new Map(this.data.map((order) => [order.name, order]));
			const candidates = cards.filter((card) => {
				const order = by_name.get(card.dataset.order);
				return (
					order?.production_route_stage === "Ready for Packing and Invoicing" &&
					flt(order.per_delivered) >= 100 &&
					flt(order.per_billed) >= 100
				);
			});
			if (!candidates.length) return;
			try {
				const completed = new Set(
					await frappe.xcall(
						`${api}.get_completed_orders`,
						{
							orders: candidates.map((card) => card.dataset.order),
						},
						"POST",
						{ silent: true }
					)
				);
				for (const card of candidates) {
					if (card.isConnected && completed.has(card.dataset.order)) {
						card.querySelector("[data-order-indicator]").innerHTML = this.order_indicator(
							by_name.get(card.dataset.order),
							"Fulfilment Complete"
						);
					}
				}
			} catch {
				// Keep the current route stage while the fulfilment check is unavailable.
			}
		}

		async load_progress(cards) {
			const orders = cards.map((card) => card.dataset.order);
			try {
				const { production, packing } = await fulfillment.get_progress_summaries(orders);
				for (const card of cards) {
					if (!card.isConnected) continue;
					const order = card.dataset.order;
					card.querySelector('[data-detail="production"]').innerHTML = metric(
						labels.production(),
						production?.[order]?.percent
					);
					card.querySelector('[data-detail="packing"]').innerHTML = fulfillment.packing_metric(
						packing?.[order]
					);
				}
			} catch {
				for (const card of cards) {
					if (!card.isConnected) continue;
					for (const kind of ["production", "packing"]) {
						card.querySelector(`[data-detail="${kind}"]`).innerHTML = metric(
							labels[kind](),
							null,
							__("Unavailable", null, "Sales Order")
						);
					}
				}
			}
		}

		toggle_detail(button, animate = true) {
			const card = button.closest("[data-order]");
			const panel = card.querySelector("[data-progress-panel]");
			const kind = button.dataset.detail;
			const open = button.getAttribute("aria-expanded") !== "true";
			let section = panel.querySelector(`[data-detail-section="${kind}"]`);
			const update = () => {
				for (const control of card.querySelectorAll("[data-detail]")) {
					control.setAttribute("aria-expanded", String(open && control === button));
				}
				if (open && !section) {
					section = document.createElement("section");
					section.className = "sales-order-card-detail-content";
					section.dataset.detailSection = kind;
					section.setAttribute("aria-label", labels[kind]());
					panel.append(section);
				}
				for (const child of panel.children) child.hidden = !open || child !== section;
				panel.classList.toggle("is-open", open);
				panel.inert = !open;
			};
			if (animate) reveal(panel, update);
			else update();
			if (open && !section.dataset.loaded) this.load_detail(section);
		}

		async load_detail(section, start = 0) {
			if (section.getAttribute("aria-busy") === "true") return;
			const panel = section.parentElement;
			const order = section.closest("[data-order]").dataset.order;
			const kind = section.dataset.detailSection;
			section.setAttribute("aria-busy", "true");
			if (!start)
				reveal(panel, () => {
					section.textContent = __("Loading...");
				});
			try {
				if (kind === "packing") {
					const data = await frappe.xcall(`${api}.get_packing_details`, { order }, "GET", {
						silent: true,
					});
					const tree = data?.tree;
					const has_packing = Boolean(
						tree?.pallets?.length || tree?.bpaks?.length || tree?.packages?.length
					);
					if (has_packing && !erpnext.sales_order_packing)
						await frappe.require("/assets/erpnext/js/custom/sales_order_packing.js");
					if (!section.isConnected) return;
					reveal(panel, () => {
						if (!has_packing) {
							fulfillment.render_empty(section, data?.restricted);
						} else {
							section.replaceChildren();
							erpnext.sales_order_packing.mount($(section), tree, data?.assembly_components);
						}
					});
				} else if (kind === "production") {
					const data = await fulfillment.get_production(order);
					if (!section.isConnected) return;
					reveal(panel, () => fulfillment.render_production(section, data));
				} else {
					const data = await fulfillment.get_documents(order, kind, start);
					if (!section.isConnected) return;
					reveal(panel, () => fulfillment.render_documents(section, kind, start, data));
				}
				section.dataset.loaded = "true";
			} catch {
				if (!section.isConnected) return;
				reveal(panel, () => {
					if (!start) section.replaceChildren();
					fulfillment.action_button(section, start, __("Retry"));
				});
			} finally {
				section.removeAttribute("aria-busy");
			}
		}

		toggle_items(button, animate = true) {
			const panel = button.parentElement.querySelector("[data-items-panel]");
			const open = button.getAttribute("aria-expanded") !== "true";
			const update = () => {
				button.setAttribute("aria-expanded", String(open));
				panel.classList.toggle("is-open", open);
				panel.inert = !open;
			};
			if (animate) reveal(panel, update);
			else update();
			if (open) this.load_items(panel);
		}

		async load_items(panel) {
			if (panel.dataset.loaded || panel.getAttribute("aria-busy") === "true") return;
			const { order, currency } = panel.closest("article").dataset;
			const content = panel.querySelector(".sales-order-card-items-content");
			panel.setAttribute("aria-busy", "true");
			reveal(panel, () => {
				content.textContent = __("Loading...");
			});
			try {
				const items = await frappe.xcall(`${api}.get_items`, { order });
				if (!panel.isConnected) return;
				reveal(panel, () => {
					content.innerHTML = items.length
						? items.map((item) => item_card(item, currency)).join("")
						: `<div class="text-muted">${text(__("Nothing to show"))}</div>`;
				});
				panel.dataset.loaded = "true";
			} catch {
				if (!panel.isConnected) return;
				reveal(panel, () => {
					content.innerHTML = `<button type="button" class="btn btn-default btn-sm" data-retry-items>${text(
						__("Retry")
					)}</button>`;
				});
			} finally {
				panel.removeAttribute("aria-busy");
			}
		}
	};
})();
