(() => {
	const totals_sections = ["section_break_31", "section_break_43", "totals_section", "base_totals_section"];
	const contact_fields = ["contact_display", "contact_mobile", "contact_phone", "contact_email"];
	const address_fields = {
		customer_address: "address_display",
		shipping_address_name: "shipping_address",
		dispatch_address_name: "dispatch_address",
		company_address: "company_address_display",
	};
	const contact_summary_field = "sales-order-contact-summary-field";
	const packing_progress = new WeakMap();
	const information_footers = new WeakMap();
	const contact_selections = new WeakMap();
	const company_contacts = new WeakMap();
	const pending_contact_updates = new WeakSet();

	function progress_metric(frm, fieldname, label) {
		const field = frm.get_field(fieldname);
		if (!field || field.get_status() === "None" || Number(field.df.mask)) return;
		const value = flt(frm.doc[fieldname], 1);
		return { label, value, text: frappe.format(value, field.df, { inline: true }) };
	}

	function render_progress(frm) {
		const header = frm.body.children(".procurement-form-header");
		header.children(".sales-order-progress").remove();
		if (!header.length || Number(frm.doc.docstatus) !== 1) return;

		const packing = packing_progress.get(frm.doc);
		const delivery =
			!Number(frm.doc.skip_delivery_note) &&
			progress_metric(frm, "per_delivered", __("Shipped", null, "Sales Order"));
		const billed = progress_metric(frm, "per_billed", __("Billed"));
		const metrics = [billed, packing, delivery].filter(Boolean);
		if (!metrics.length) return;

		const section = $('<section class="sales-order-progress">')
			.attr("aria-label", __("Order Fulfilment"))
			.appendTo(header);
		const grid = $('<div class="sales-order-progress-metrics">').appendTo(section);
		for (const { label, value, text } of metrics) {
			const metric = $("<div>").appendTo(grid);
			const caption = $('<div class="sales-order-progress-caption">').appendTo(metric);
			$("<span>").text(label).appendTo(caption);
			$("<strong>").text(text).appendTo(caption);
			$("<progress>")
				.attr({
					max: 100,
					value: Math.max(0, Math.min(100, value)),
					"aria-label": label,
					"aria-valuetext": text,
				})
				.appendTo(metric);
		}
	}

	function update_attachment_progress(frm, data) {
		erpnext.sales_order_packing.update(frm, data.tree);
		const planned = flt(data.total_planned);
		if (planned > 0 && (data.package_count || data.pallet_count || data.bpak_count)) {
			packing_progress.set(frm.doc, {
				label: __("Packing", null, "Sales Order"),
				value: flt(data.overall_pct),
				text: `${flt(data.total_attached)} / ${planned}`,
			});
		} else {
			packing_progress.delete(frm.doc);
		}
		render_progress(frm);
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

	function apply(frm, enabled) {
		apply_title(frm, enabled);
		apply_order_information(frm, enabled);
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

	frappe.ui.form.on(
		"Sales Order",
		Object.fromEntries(
			[
				"contact_person",
				"company_contact_person",
				...contact_fields,
				...Object.keys(address_fields),
				...Object.values(address_fields),
			].map((fieldname) => [fieldname, schedule_contact_update])
		)
	);

	erpnext.sales_order_form = {
		apply,
		update_attachment_progress,
		messenger_number,
		append_messenger_buttons,
	};
})();
