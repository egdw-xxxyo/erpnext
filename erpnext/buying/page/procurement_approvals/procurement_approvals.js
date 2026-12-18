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
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
	const value = (text) => escape(text == null || text === "" ? "—" : text);
	const money = (amount, currency) => value(amount == null ? null : format_currency(amount, currency, 2));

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
			this.root.on("click", "[data-retry-approvals]", () => this.refresh());
		}

		async refresh({ approved = false } = {}) {
			const request = ++this.request;
			this.completed = false;
			if (!this.cards.length) this.content.text(__("Loading..."));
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
				if (this.completed) this.content.find(".procurement-approvals-home").trigger("focus");
			} catch {
				if (request !== this.request) return;
				this.content.html(`<div class="procurement-approvals-empty">
					${escape(__("Could not load approvals."))}
					<button class="btn btn-default btn-sm" data-retry-approvals>${escape(__("Retry"))}</button>
				</div>`);
			}
		}

		render() {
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
			const id = escape(card.approval);
			const expanded = !this.collapsed.has(card.approval);
			const is_busy = this.busy.has(card.approval);
			const link = escape(frappe.utils.get_form_link(card.doctype, card.name));
			const details_id = `procurement-approval-items-${id}`;
			const creation = card.creation && frappe.datetime.convert_to_user_tz(card.creation, false);
			const created = creation
				? `<span class="procurement-approval-created">
					${escape(__("Created"))}
					<time datetime="${escape(creation.format("YYYY-MM-DD"))}">
						${escape(creation.format(frappe.datetime.get_user_date_fmt().toUpperCase()))}
					</time>
				</span>`
				: "";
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
						<a href="${link}" data-approval-link="${id}">${escape(card.name)}</a>
						${card.unseen ? `<span class="procurement-approval-new">${escape(__("New to review"))}</span>` : ""}
					</div>
					<strong class="procurement-approval-total">${money(card.total, card.currency)}</strong>
					<button type="button" class="procurement-approval-toggle" data-toggle-approval="${id}"
						aria-expanded="${expanded}" aria-controls="${details_id}" aria-label="${escape(__("Items"))}">
						${frappe.utils.icon("chevron-down", "sm")}
					</button>
				</div>
				<dl class="procurement-approval-facts">
					<div><dt>${escape(__("Initiator"))}</dt><dd>${value(card.initiator)}</dd></div>
					<div><dt>${escape(__("Lead Buyer"))}</dt><dd>${value(card.buyer)}</dd></div>
					<div><dt>${escape(__(card.doctype === "Recurring Purchase" ? "Notes" : "Order Justification"))}</dt>
						<dd class="procurement-approval-justification">${value(card.justification)}</dd></div>
				</dl>
				<div class="procurement-approval-items" id="${details_id}" ${expanded ? "" : "hidden"}>
					${expanded ? this.render_items(card) : ""}
				</div>
				<div class="procurement-approval-footer">
					${created}
					<div class="procurement-approval-decisions">${buttons}</div>
				</div>
			</article>`;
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
		wrapper.procurement_approvals.refresh();
	};
})();
