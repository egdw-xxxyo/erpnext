(() => {
	const notes = [
		"item_requirements",
		"component_requirements",
		"technical_requirements",
		"production_notes",
	];
	const status_colors = {
		Draft: "gray",
		"Awaiting Production Reply": "blue",
		"Changes Proposed": "orange",
		Feasible: "green",
		Rejected: "red",
		Confirmed: "blue",
		"Item Linked": "green",
	};
	const decision_colors = {
		"Send to Production": "blue",
		"Resubmit Request": "blue",
		"Mark Feasible": "green",
		"Revise Request": "orange",
		"Propose Changes": "orange",
		"Reject Request": "red",
		"Confirm Configuration": "blue",
		"Link Item to Order": "green",
	};
	const selected_tabs = new WeakMap();
	const compact_field = "production-request-compact-field";
	const hidden_tab = "production-request-tab-hidden";

	function display_field(frm, fieldname) {
		const field = frm.get_field(fieldname);
		if (!field || field.get_status() === "None" || Number(field.df.mask)) return null;
		return field;
	}

	function add_detail(container, label, value, href) {
		const entry = $("<div>").appendTo(container);
		$("<dt>").text(label).appendTo(entry);
		const description = $("<dd>").appendTo(entry);
		if (href) {
			$("<a>").attr("href", href).text(value).appendTo(description);
		} else {
			description.text(value);
		}
	}

	function render_overview(frm, section) {
		const details = $('<dl class="production-request-overview production-request-generated">');
		for (const fieldname of ["sales_order", "item_template", "item", "qty"]) {
			const field = display_field(frm, fieldname);
			if (!field || field.get_status() === "Write") continue;
			field.$wrapper.addClass(compact_field);
			const value = frm.doc[fieldname];
			if (value == null || value === "") continue;
			const href =
				field.df.fieldtype === "Link" ? frappe.utils.get_form_link(field.df.options, value) : null;
			add_detail(details, __(field.df.label), value, href);
		}
		if (details.children().length) details.prependTo(section);
	}

	function render_notes(frm, section) {
		const details = $('<dl class="production-request-notes production-request-generated">');
		for (const fieldname of notes) {
			const field = display_field(frm, fieldname);
			if (!field || field.get_status() === "Write") continue;
			field.$wrapper.addClass(compact_field);
			if (frm.doc[fieldname]?.trim()) add_detail(details, __(field.df.label), frm.doc[fieldname]);
		}
		if (details.children().length) details.appendTo(section);
	}

	function render_history(frm, section) {
		const history = $('<ol class="production-request-history production-request-generated">').appendTo(
			section
		);
		const rows = frm.doc.revisions || [];
		if (!rows.length) {
			$('<li class="text-muted">').text(__("No review history yet")).appendTo(history);
			return;
		}
		for (const revision of [...rows].reverse()) {
			const card = $('<li class="production-request-history-card">').appendTo(history);
			const header = $("<header>").appendTo(card);
			$('<span class="indicator-pill no-indicator-dot">')
				.addClass(decision_colors[revision.decision] || "gray")
				.text(__(revision.decision))
				.appendTo(header);
			const meta = $("<div>").appendTo(header);
			if (revision.recorded_by) meta.append(erpnext.entity.user(revision.recorded_by));
			if (revision.recorded_at) {
				$("<time>")
					.attr("datetime", revision.recorded_at.replace(" ", "T"))
					.text(frappe.datetime.str_to_user(revision.recorded_at))
					.appendTo(meta);
			}
			if (revision.note)
				$('<p class="production-request-history-note">').text(revision.note).appendTo(card);
			if (revision.configuration_summary || revision.request_details) {
				const details = $("<details>").appendTo(card);
				$("<summary>")
					.text(__("Request Details", null, "Production Request Revision"))
					.appendTo(details);
				const contents = $('<dl class="production-request-notes">').appendTo(details);
				if (revision.configuration_summary) {
					add_detail(contents, __("Configuration"), revision.configuration_summary);
				}
				if (revision.request_details) add_detail(contents, __("Request"), revision.request_details);
			}
		}
	}

	function render_tabs(frm, context, configuration, history) {
		const nav = $('<div class="form-tabs-list production-request-generated">').insertBefore(context);
		const tabs = $('<div class="nav form-tabs" role="tablist">')
			.attr("aria-label", __("Production Request"))
			.appendTo(nav);
		const panels = [context.add(configuration), history];
		const buttons = [__("Details"), __("Review History")].map((label) =>
			$('<button type="button" class="nav-link" role="tab">').text(label).appendTo(tabs)
		);
		const select = (index, focus = false) => {
			selected_tabs.set(frm.doc, index);
			for (const [i, button] of buttons.entries()) {
				const active = i === index;
				button
					.toggleClass("active", active)
					.attr({ "aria-selected": String(active), tabindex: active ? 0 : -1 });
				panels[i].toggleClass(hidden_tab, !active);
			}
			if (focus) buttons[index].trigger("focus");
		};
		for (const [index, button] of buttons.entries()) {
			button
				.on("click", () => select(index))
				.on("keydown", (event) => {
					if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
					event.preventDefault();
					select(event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index, true);
				});
		}
		select(selected_tabs.get(frm.doc) || 0);
	}

	function apply(frm, enabled) {
		frm.body.find(".production-request-generated").remove();
		frm.body
			.find(`.${compact_field}, .${hidden_tab}, .production-request-context`)
			.removeClass(`${compact_field} ${hidden_tab} production-request-context`);
		if (!enabled) return;

		const context = frm
			.get_field("sales_order")
			.$wrapper.closest(".form-section")
			.addClass("production-request-context");
		const configuration = frm.layout.sections_dict.request_section.wrapper;
		const history = frm.layout.sections_dict.revision_section.wrapper.addClass(
			"production-request-history-section"
		);
		frm.get_field("status").$wrapper.addClass(compact_field);
		if (!frm.is_new()) render_overview(frm, context);
		render_notes(frm, configuration);
		if (frm.is_new() || !display_field(frm, "revisions")) {
			history.addClass(hidden_tab);
		} else {
			frm.get_field("revisions").$wrapper.addClass(compact_field);
			render_history(frm, history);
			render_tabs(frm, context, configuration, history);
		}
	}

	erpnext.production_request_form = {
		apply,
		get_title(frm) {
			return display_field(frm, "item_template") && frm.doc.item_template;
		},
		get_indicator(frm) {
			const status = display_field(frm, "status") && frm.doc.status;
			return status ? [__(status), status_colors[status] || "gray"] : null;
		},
	};
})();
