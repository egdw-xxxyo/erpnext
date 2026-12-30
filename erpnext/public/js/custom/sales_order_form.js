(() => {
	const totals_sections = ["section_break_31", "section_break_43", "totals_section", "base_totals_section"];
	const more_info_sections = [
		"accounting_dimensions_section",
		"currency_and_price_list",
		"taxes_section",
		"section_break_40",
		"additional_discount_section",
		"sec_tax_breakup",
		"pricing_rule_details",
	];
	const contact_fields = ["contact_display", "contact_mobile", "contact_phone", "contact_email"];
	const address_fields = {
		customer_address: "address_display",
		shipping_address_name: "shipping_address",
		dispatch_address_name: "dispatch_address",
		company_address: "company_address_display",
	};
	const contact_summary_field = "sales-order-contact-summary-field";
	const fulfillment = erpnext.sales_order_fulfillment;
	const information_footers = new WeakMap();
	const moved_more_info_sections = new WeakMap();
	const contact_selections = new WeakMap();
	const company_contacts = new WeakMap();
	const pending_contact_updates = new WeakSet();

	function progress_value(frm, fieldname) {
		const field = frm.get_field(fieldname);
		return field && field.get_status() !== "None" && !Number(field.df.mask)
			? flt(frm.doc[fieldname], 1)
			: null;
	}

	function render_progress(frm) {
		const doc = frm.doc;
		const header = frm.body.children(".procurement-form-header");
		if (!header.length || Number(doc.docstatus) !== 1) return;
		const { labels, metric, reveal } = fulfillment;

		const section = $('<section class="sales-order-progress">')
			.attr("aria-label", __("Order Fulfilment"))
			.appendTo(header);
		const grid = $('<div class="sales-order-progress-metrics">').appendTo(section);
		const panel = $('<div class="sales-order-card-reveal sales-order-form-progress-detail" inert>')
			.attr("id", "sales-order-fulfilment-detail")
			.appendTo(section)[0];
		const controls = new Map();
		let active_kind;
		let production_request;
		const current = () => frm.doc === doc && section[0].isConnected;

		const values = {
			shipping: progress_value(frm, "per_delivered"),
			billing: progress_value(frm, "per_billed"),
		};
		for (const kind of Object.keys(labels)) {
			const label = labels[kind]();
			const control = $('<button type="button" class="sales-order-card-metric-button">')
				.html(metric(label, values[kind]))
				.appendTo(grid);
			controls.set(kind, control);
			if (kind === "packing") {
				control.on("click", () => {
					if (active_kind) toggle_detail(active_kind);
					erpnext.sales_order_packing.open(frm);
				});
			} else {
				control.attr({ "aria-expanded": "false", "aria-controls": panel.id });
				control.on("click", () => toggle_detail(kind));
			}
		}

		function toggle_detail(kind) {
			active_kind = active_kind === kind ? null : kind;
			let content;
			reveal(panel, () => {
				for (const [name, control] of controls) {
					if (name !== "packing") control.attr("aria-expanded", name === active_kind);
				}
				panel.classList.toggle("is-open", Boolean(active_kind));
				panel.inert = !active_kind;
				panel.replaceChildren();
				if (active_kind) {
					content = $('<section class="sales-order-card-detail-content">')
						.attr("aria-label", labels[kind]())
						.appendTo(panel)[0];
				}
			});
			if (content) load_detail(content, kind);
		}

		function get_production() {
			production_request ||= fulfillment.get_production(doc.name).then(
				(data) => {
					if (current())
						controls.get("production").html(metric(labels.production(), data?.percent));
					return data;
				},
				(error) => {
					production_request = null;
					throw error;
				}
			);
			return production_request;
		}

		async function load_detail(content, kind, start = 0) {
			if (content.getAttribute("aria-busy") === "true") return;
			content.setAttribute("aria-busy", "true");
			if (!start) content.textContent = __("Loading...");
			try {
				const data = await (kind === "production"
					? get_production()
					: fulfillment.get_documents(doc.name, kind, start));
				if (!current() || !content.isConnected) return;
				reveal(panel, () => {
					if (kind === "production") fulfillment.render_production(content, data);
					else fulfillment.render_documents(content, kind, start, data);
				});
			} catch {
				if (!current() || !content.isConnected) return;
				if (!start) content.replaceChildren();
				fulfillment.action_button(content, start, __("Retry"));
			} finally {
				content.removeAttribute("aria-busy");
			}
		}

		$(panel).on("click", "[data-load-documents]", (event) => {
			const content = event.currentTarget.closest("section");
			load_detail(content, active_kind, Number(event.currentTarget.dataset.loadDocuments));
		});
		get_production().catch(() => {
			if (current())
				controls
					.get("production")
					.html(metric(labels.production(), null, __("Unavailable", null, "Sales Order")));
		});
		fulfillment.get_packing_summaries([doc.name]).then(
			(rows) => {
				if (current()) controls.get("packing").html(fulfillment.packing_metric(rows?.[doc.name]));
			},
			() => {
				if (current())
					controls
						.get("packing")
						.html(metric(labels.packing(), null, __("Unavailable", null, "Sales Order")));
			}
		);
	}

	function update_attachment_progress(frm, data) {
		erpnext.sales_order_packing.update(frm, data.tree);
	}

	function render_author(frm) {
		if (frm.is_new() || !frm.doc.owner) return;
		const owner = frm.body.children(".procurement-form-header").find(".procurement-form-people");
		owner
			.empty()
			.addClass("sales-order-author")
			.append($("<span>").text(`${__("Created")}:`), erpnext.entity.user(frm.doc.owner));
	}

	function apply_delivery_date(field, compact) {
		const editable =
			compact && field.get_status() === "Write" && field.$input?.length && field.datepicker;
		field.$wrapper.toggleClass("sales-order-delivery-date", Boolean(editable));
		const button = field.$wrapper.find(".sales-order-delivery-picker");
		if (!editable) {
			button.remove();
			return;
		}
		if (button.length) return;

		const label = __(field.df.label);
		$('<button type="button" class="btn btn-default btn-xs sales-order-delivery-picker">')
			.attr({ title: label, "aria-label": label })
			.html(frappe.utils.icon("calendar", "sm"))
			.on("click", (event) => {
				event.stopPropagation();
				if (field.get_status() !== "Write") return;
				field.$input[0].focus({ preventScroll: true });
				if (!field.datepicker.visible) field.datepicker.show();
			})
			.appendTo(field.$input.parent());
	}

	function apply_title(frm, enabled) {
		const field = frm.get_field("title");
		const header = frm.body.children(".procurement-form-header");
		field?.$wrapper.toggleClass("sales-order-title-field", enabled && header.length > 0);
		if (!enabled || field?.get_status() !== "Write" || Number(field.df.mask)) return;
		const title = header.find(".procurement-form-heading > h2");
		if (!title.length) return;

		const row = $('<div class="sales-order-title">').insertBefore(title).append(title);
		const label = __("Edit Sales Order Title");
		const edit = $('<button type="button" class="btn btn-default btn-xs sales-order-title-edit">')
			.attr({ title: label, "aria-label": label })
			.html(frappe.utils.icon("edit", "sm"))
			.appendTo(row);
		const editor = $('<form class="sales-order-title-editor" hidden>').appendTo(row);
		const input = $('<input type="text" class="form-control">')
			.attr("aria-label", __("Title"))
			.appendTo(editor);
		const confirm = $('<button type="submit" class="btn btn-primary btn-xs">')
			.text(__("Apply"))
			.appendTo(editor);
		const cancel = $('<button type="button" class="btn btn-default btn-xs">')
			.text(__("Cancel"))
			.appendTo(editor);
		const doc = frm.doc;
		const toggle = (editing) => {
			row.toggleClass("is-editing", editing);
			editor.prop("hidden", !editing);
			if (editing) {
				input.attr("placeholder", title.text()).val(doc.title || "");
				input[0].focus();
				input[0].select();
			} else edit[0].focus();
		};
		edit.on("click", () => toggle(true));
		cancel.on("click", () => toggle(false));
		editor.on("keydown", (event) => {
			if (event.key !== "Escape") return;
			event.stopPropagation();
			toggle(false);
		});
		editor.on("submit", async (event) => {
			event.preventDefault();
			if (frm.doc !== doc || field.get_status() !== "Write" || confirm.prop("disabled")) return;
			confirm.prop("disabled", true);
			try {
				await frm.set_value("title", input.val().trim());
				if (editor[0].isConnected) toggle(false);
			} finally {
				confirm.prop("disabled", false);
			}
		});
	}

	function apply_information_footer(frm, section, compact, references) {
		let layout = information_footers.get(frm);
		if (layout && (!compact || layout.section !== section)) {
			for (const [marker, node] of layout.moved) marker.replaceWith(node);
			layout.footer.remove();
			information_footers.delete(frm);
			layout = null;
		}
		const company_field = frm.get_field("company");
		const company_name = frm.doc.company;
		const show_company =
			compact &&
			company_name &&
			company_field &&
			!Number(company_field.df.mask) &&
			company_field.get_status() !== "Write" &&
			frappe.perm.has_perm(frm.doctype, company_field.df.permlevel || 0, "read", frm.doc);
		company_field?.$wrapper.toggleClass("sales-order-company-field", Boolean(show_company));
		if (!compact || !section?.body?.length) return;
		if (!layout) {
			const footer = $('<div class="sales-order-information-footer">').appendTo(section.body);
			const barcode = $('<div class="sales-order-information-barcode">').appendTo(footer);
			const details = $('<div class="sales-order-information-references">').appendTo(footer);
			const company = $('<div class="sales-order-information-company">').appendTo(details);
			layout = { section, footer, barcode, details, company, moved: [] };
			information_footers.set(frm, layout);
		}
		function move(wrapper, target) {
			if (!wrapper?.length || wrapper.parent()[0] === target[0]) return;
			const marker = document.createComment("sales-order-field-position");
			wrapper.before(marker).appendTo(target);
			layout.moved.push([marker, wrapper[0]]);
		}
		move(section.wrapper.children(".sales-order-barcode-mount"), layout.barcode);
		for (const field of references) move(field.$wrapper, layout.details);
		move(company_field?.$wrapper, layout.details);
		layout.company.empty().appendTo(layout.details);
		if (show_company) {
			layout.company.append(
				erpnext.entity.html({
					name: company_name,
					sub: __("Company"),
					key: company_name,
					route: frappe.model.can_read("Company") ? ["Form", "Company", company_name] : null,
				})
			);
		}
	}

	function apply_order_information(frm, enabled) {
		const section = frm.layout.sections_dict.customer_section;
		const compact = Boolean(section && enabled && Number(frm.doc.docstatus) > 0);
		frm.get_field("tax_id")?.$wrapper.toggleClass(
			"sales-order-draft-tax-id",
			enabled && !Number(frm.doc.docstatus)
		);
		const references = ["dotchain_no", "po_no"].map((name) => frm.get_field(name)).filter(Boolean);
		section?.wrapper.toggleClass("sales-order-information-card", compact);
		for (const field of new Set([...(section?.fields_list || []), ...references])) {
			const { fieldname, fieldtype, mask } = field.df;
			const readonly =
				compact &&
				!Number(mask) &&
				["Check", "Data", "Date", "Link", "Select", "Time"].includes(fieldtype) &&
				field.get_status() === "Read";
			const value = frm.doc[fieldname];
			const empty = fieldtype === "Check" ? !Number(value) : !String(value ?? "").trim();
			field.$wrapper
				.toggleClass("sales-order-information-readonly", readonly)
				.toggleClass("sales-order-information-empty", readonly && empty);
			if (fieldname === "delivery_date") apply_delivery_date(field, compact);
		}
		apply_information_footer(frm, section, compact, references);
	}

	function get_summary_value(frm, name) {
		const field = frm.get_field(name);
		if (!field || Number(field.df.mask)) return "";
		// The standard form already loads the email, but its control is hidden by default.
		const show_email =
			name === "contact_email" &&
			!field.df.hidden_due_to_dependency &&
			frappe.perm.has_perm(frm.doctype, field.df.permlevel || 0, "read", frm.doc);
		return field.get_status() !== "None" || show_email ? frm.doc[name] || "" : "";
	}

	function messenger_number(phone) {
		if (!/^[+\d().\s-]+$/.test(phone)) return "";
		let digits = phone.replace(/\D/g, "");
		if (/^0\d{9}$/.test(digits)) digits = `38${digits}`;
		else if (digits.startsWith("00")) digits = digits.slice(2);
		return /^[1-9]\d{9,14}$/.test(digits) ? digits : "";
	}

	function append_messenger_buttons(actions, number) {
		for (const [label, icon, url] of [
			[__("Telegram"), "paper-plane", `https://t.me/+${number}`],
			[__("WhatsApp"), "whatsapp", `https://wa.me/${number}`],
			[__("Viber"), "phone", `viber://chat?number=%2B${number}`],
		]) {
			$('<a class="btn btn-xs btn-default" target="_blank" rel="noopener noreferrer">')
				.attr("href", url)
				.text(` ${label}`)
				.prepend($('<i aria-hidden="true">').addClass(`fa fa-${icon}`))
				.appendTo(actions);
		}
	}

	function get_selection_values(frm, fieldname, name, fields) {
		if (!contact_selections.has(frm.doc)) contact_selections.set(frm.doc, new Map());
		const selections = contact_selections.get(frm.doc);
		const values = fields.map((field) => get_summary_value(frm, field));
		let selection = selections.get(fieldname);
		if (selection?.name !== name) {
			selection = { name, previous_values: selection?.values, values };
			selections.set(fieldname, selection);
		}
		selection.values = values;
		// The link changes before Frappe populates the corresponding display fields.
		if (selection.previous_values?.some((value, index) => value !== values[index])) {
			delete selection.previous_values;
		}
		return selection.previous_values ? [] : values;
	}

	function make_summary_card(picker, doctype, name, title) {
		const card = $('<article class="procurement-created-card sales-order-contact-card">').insertAfter(
			picker.$wrapper
		);
		picker.$wrapper.toggleClass(contact_summary_field, picker.get_status() === "Read");
		$('<div class="procurement-created-card-heading">')
			.append(
				erpnext.entity.html({
					name: title || frappe.utils.get_link_title(doctype, name) || name,
					sub: __(picker.df.label),
					key: name,
					route: frappe.model.can_read(doctype) ? ["Form", doctype, name] : null,
				})
			)
			.appendTo(card);
		return card;
	}

	function append_contact_details(card, mobile, landline, email) {
		const mobile_number = messenger_number(mobile || "");
		const landline_number = messenger_number(landline || "");
		const number = mobile_number || landline_number;
		const phone = !mobile_number && landline_number ? landline : mobile || landline;
		if (!phone && !email) return;
		const details = $("<dl>").appendTo(card);
		if (phone) {
			const item = $("<div>").appendTo(details);
			$("<dt>").text(__("Phone")).appendTo(item);
			const value = $("<dd>").appendTo(item);
			if (number) {
				$("<a>").attr("href", `tel:+${number}`).text(phone).appendTo(value);
			} else value.text(phone);
		}
		if (email) {
			const item = $("<div>").appendTo(details);
			const email_label = __("Email");
			$("<dt>").text(email_label).appendTo(item);
			const value = $("<dd>").appendTo(item);
			$("<span>").text(email).appendTo(value);
			const copy_label = __("Copy {0}", [email_label]);
			$('<button type="button" class="btn btn-default btn-xs">')
				.attr({ title: copy_label, "aria-label": copy_label })
				.html(frappe.utils.icon("copy", "sm"))
				.on("click", () => frappe.utils.copy_to_clipboard(email))
				.appendTo(value);
		}
		if (!number) return;
		const actions = $('<div class="procurement-supplier-actions">').appendTo(card);
		append_messenger_buttons(actions, number);
	}

	function render_address_contacts(frm) {
		frm.body.find(".sales-order-contact-card").remove();
		frm.body.find(`.${contact_summary_field}`).removeClass(contact_summary_field);
		if (!frm.body.children(".procurement-form-header").length) return;

		for (const fieldname of [...Object.values(address_fields), ...contact_fields]) {
			const field = frm.get_field(fieldname);
			field?.$wrapper.toggleClass(contact_summary_field, field.get_status() === "Read");
		}

		for (const [fieldname, display_field] of Object.entries(address_fields)) {
			const name = get_summary_value(frm, fieldname);
			const [display] = get_selection_values(frm, fieldname, name, [display_field]);
			if (!name) continue;
			const card = make_summary_card(frm.get_field(fieldname), "Address", name);
			const text = frappe.utils
				.html2text((display || "").replace(/<br\b[^>]*>|<\/(?:div|p|li)>/gi, "\n"))
				.trim();
			if (text) $('<div class="sales-order-address-text">').text(text).appendTo(card);
		}

		const contact = get_summary_value(frm, "contact_person");
		const [display, mobile, landline, email] = get_selection_values(
			frm,
			"contact_person",
			contact,
			contact_fields
		);
		if (contact) {
			const card = make_summary_card(frm.get_field("contact_person"), "Contact", contact, display);
			append_contact_details(card, mobile, landline, email);
		}

		const company_contact = get_summary_value(frm, "company_contact_person");
		if (!company_contact) return;
		const details = get_company_contact(frm, company_contact);
		const card = make_summary_card(
			frm.get_field("company_contact_person"),
			"Contact",
			company_contact,
			details?.full_name
		);
		append_contact_details(card, details?.phone, "", details?.email);
	}

	function get_company_contact(frm, name) {
		if (!frappe.model.can_read("Contact")) return;
		const doc = frm.doc;
		const previous = company_contacts.get(doc);
		if (previous?.name === name) return previous.details;

		const entry = { name };
		company_contacts.set(doc, entry);
		frappe.xcall("erpnext.support.repair_access.contact_details", { contact: name }).then(
			(details) => {
				entry.details = details;
				if (
					frm.doc === doc &&
					doc.company_contact_person === name &&
					company_contacts.get(doc) === entry
				) {
					schedule_contact_update(frm);
				}
			},
			() => {}
		);
	}

	function schedule_contact_update(frm) {
		if (pending_contact_updates.has(frm)) return;
		pending_contact_updates.add(frm);
		requestAnimationFrame(() => {
			pending_contact_updates.delete(frm);
			render_address_contacts(frm);
		});
	}

	function apply_more_info_sections(layout, enabled) {
		const moved = moved_more_info_sections.get(layout);
		if (enabled === Boolean(moved)) return;
		const tab = layout.tabs.find(({ df }) => df.fieldname === "more_info");
		if (!tab) return;

		if (enabled) {
			const sections = [];
			for (const name of more_info_sections) {
				const section = layout.sections_dict[name];
				if (!section || section.wrapper.parent()[0] === tab.wrapper[0]) continue;
				const marker = document.createComment("sales-order-section-position");
				section.wrapper.before(marker);
				const original_tabs = section.fields_list.map((field) => [field, field.tab]);
				for (const [field] of original_tabs) tab.add_field(field);
				sections.push({ section, marker, original_tabs });
			}
			tab.wrapper.prepend(...sections.map(({ section }) => section.wrapper[0]));
			moved_more_info_sections.set(layout, sections);
		} else {
			for (const { section, marker, original_tabs } of moved) {
				marker.replaceWith(section.wrapper[0]);
				for (const [field, original_tab] of original_tabs) field.tab = original_tab;
			}
			moved_more_info_sections.delete(layout);
		}

		tab.refresh();
		if (tab.is_active() && tab.is_hidden()) layout.fields_dict.items?.tab?.set_active();
	}

	function apply(frm, enabled) {
		apply_title(frm, enabled);
		apply_order_information(frm, enabled);
		apply_more_info_sections(frm.layout, enabled);
		for (const name of totals_sections) {
			frm.layout.sections_dict[name]?.wrapper.toggleClass("sales-order-totals-card", enabled);
		}
		const header = enabled ? frm.body.children(".procurement-form-header") : null;
		erpnext.sales_order_production_route.render(frm, header);
		if (enabled) {
			render_author(frm);
			render_progress(frm);
		}
		render_address_contacts(frm);
		erpnext.sales_order_recipients.apply(frm, enabled);
		erpnext.sales_order_wizard.apply(frm, enabled);
	}

	frappe.ui.form.on("Sales Order", {
		...Object.fromEntries(
			[
				"contact_person",
				"company_contact_person",
				...contact_fields,
				...Object.keys(address_fields),
				...Object.values(address_fields),
			].map((fieldname) => [fieldname, schedule_contact_update])
		),
		on_submit(frm) {
			const name = frm.docname;
			requestAnimationFrame(() => {
				const [view, doctype, docname] = frappe.get_route();
				if (view !== "Form" || doctype !== frm.doctype || docname !== name) return;
				frm.get_field("items")?.tab?.set_active();
				frm.page.wrapper[0]?.scrollIntoView({ block: "start", behavior: "instant" });
			});
		},
	});

	erpnext.sales_order_form = {
		apply,
		update_attachment_progress,
		messenger_number,
		append_messenger_buttons,
	};
})();
