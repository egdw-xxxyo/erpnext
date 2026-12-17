(() => {
	const api = "erpnext.buying.page.procurement_approvals.procurement_approvals";
	const filters = [
		["", __("All")],
		["Consolidated Purchase Order", __("Consolidated Orders")],
		["Payment Request", __("Requests for Payment")],
		["Recurring Purchase", __("Recurring Purchases")],
	];
	const decisions = [
		["Відхилити", __("Reject"), "reject"],
		["Повернути на доопрацювання", __("Return for Rework"), "rework"],
		["Погодити", __("Approve"), "approve"],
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
			this.filter = "";
			this.details = new Map();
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
			this.root.on("click", "[data-approval-link]", (event) => this.open_document(event));
			this.root.on("click", "[data-decision]", (event) => {
				const { approval, decision } = event.currentTarget.dataset;
				this.choose(approval, decision);
			});
			this.root.on("click", "[data-retry-approvals]", () => this.refresh());
			this.root.on("click", "[data-retry-items]", (event) => {
				this.load_items(event.currentTarget.dataset.retryItems);
			});
		}

		async refresh() {
			const request = ++this.request;
			if (!this.cards.length) this.content.text(__("Loading..."));
			try {
				const result = await frappe.call({ method: `${api}.get_queue`, type: "GET" });
				if (request !== this.request) return;
				this.cards = result.message || [];
				this.details.clear();
				const open = this.cards.find((card) => card.approval === this.expanded);
				this.expanded = open?.approval;
				this.render();
				if (open) this.load_items(open.approval);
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
				visible.length
					? visible.map((card) => this.render_card(card)).join("")
					: `<div class="procurement-approvals-empty">${escape(__("Nothing to approve"))}</div>`
			);
			if (focused_card)
				this.root.find(`[data-toggle-approval="${CSS.escape(focused_card)}"]`).trigger("focus");
			if (focused_tab) this.tabs.find('[aria-pressed="true"]').trigger("focus");
		}

		render_card(card) {
			const id = escape(card.approval);
			const expanded = this.expanded === card.approval;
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
					${expanded ? this.render_items(card.approval) : ""}
				</div>
				<div class="procurement-approval-decisions">${buttons}</div>
			</article>`;
		}

		render_items(approval) {
			const detail = this.details.get(approval);
			if (!detail) return `<p class="text-muted">${escape(__("Loading..."))}</p>`;
			if (detail.failed) {
				return `<p class="text-muted">${escape(__("Could not load approval items."))}
					<button class="btn btn-default btn-sm" data-retry-items="${escape(approval)}">${escape(
					__("Retry")
				)}</button></p>`;
			}
			if (!detail.rows.length) return `<p class="text-muted">${escape(__("No items to display"))}</p>`;
			const headers = [__("Item"), __("Supplier"), __("Qty"), __("Unit Price"), __("Amount")];
			const rows = detail.rows.map(
				(row) => `<tr>
				<td>${value(row.item)}</td><td>${value(row.supplier)}</td>
				<td>${value(row.qty)} ${escape(row.uom)}</td>
				<td>${money(row.rate, detail.currency)}</td><td>${money(row.amount, detail.currency)}</td>
			</tr>`
			);
			return `<h3>${escape(__("Items"))}</h3><div class="procurement-approval-table">
				<table><thead><tr>${headers.map((label) => `<th scope="col">${escape(label)}</th>`).join("")}</tr></thead>
				<tbody>${rows.join("")}</tbody></table></div>`;
		}

		toggle(approval) {
			this.expanded = this.expanded === approval ? null : approval;
			this.render();
			this.root.find(`[data-toggle-approval="${CSS.escape(approval)}"]`).trigger("focus");
			if (this.expanded && !this.details.has(approval)) this.load_items(approval);
		}

		async load_items(approval) {
			const request = this.request;
			this.details.delete(approval);
			this.render();
			try {
				const response = await frappe.call({ method: `${api}.view_approval`, args: { approval } });
				if (request !== this.request) return;
				this.details.set(approval, response.message || { rows: [] });
				const card = this.cards.find((candidate) => candidate.approval === approval);
				if (card) card.unseen = false;
			} catch {
				if (request !== this.request) return;
				this.details.set(approval, { failed: true });
			}
			this.render();
		}

		async open_document(event) {
			const card = this.cards.find(
				(candidate) => candidate.approval === event.currentTarget.dataset.approvalLink
			);
			if (!card) return;
			const new_tab = event.ctrlKey || event.metaKey || event.shiftKey;
			if (!new_tab) event.preventDefault();
			try {
				if (card.unseen) {
					await frappe.call({
						method: `${api}.view_approval`,
						args: { approval: card.approval, with_items: 0 },
					});
					card.unseen = false;
					this.render();
				}
			} catch {
				// The full form can still be opened when the approval has expired.
			} finally {
				if (!new_tab) frappe.set_route("Form", card.doctype, card.name);
			}
		}

		choose(approval, action) {
			if (this.busy.has(approval)) return;
			const entry = decisions.find(([key]) => key === action);
			if (!entry) return;
			if (entry[2] === "approve") {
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
			try {
				await frappe.call({ method: `${api}.decide`, args: { approval, action, reason } });
				frappe.show_alert({ message: __("Decision recorded"), indicator: "green" });
				return true;
			} catch {
				return false;
			} finally {
				this.busy.delete(approval);
				await this.refresh();
			}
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
