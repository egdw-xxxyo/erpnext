(() => {
	const fieldname = "custom_order_justification";
	const section = "custom_order_justification_section";
	const authors = "custom_order_justification_authors";
	const inherited = "custom_order_justification_inherited";
	const editable_states = ["Draft", "Чернетка", "Потребує доопрацювання"];
	const pending_references = new WeakMap();

	function refresh(frm) {
		const field = frm.get_field(fieldname);
		if (!field) return;
		const { doc } = frm;
		const applies =
			(doc.doctype !== "Material Request" || doc.material_request_type === "Purchase") &&
			(doc.doctype !== "Payment Request" ||
				doc.payment_request_type === "Outward" ||
				doc.reference_doctype === "Purchase Invoice");
		const locked =
			Number(doc.docstatus) !== 0 ||
			(Boolean(doc.workflow_state) && !editable_states.includes(doc.workflow_state));
		frm.toggle_display([section, fieldname], applies);
		frm.toggle_enable(fieldname, applies && !locked && !Number(doc[inherited]));
		frm.toggle_reqd(fieldname, applies && !locked && !Number(doc[inherited]));

		field.$wrapper.children(".order-justification-author").remove();
		if (
			!applies ||
			!doc[fieldname] ||
			!doc[authors] ||
			field.get_status() === "None" ||
			Number(field.df.mask)
		)
			return;
		render_authors(field.$wrapper, Object.entries(JSON.parse(doc[authors])));
	}

	function render_authors(wrapper, entries) {
		if (!entries.length) return;
		const footer = $('<div class="order-justification-author">').appendTo(wrapper);
		const actions_by_user = new Map();
		for (const [user, name] of entries) {
			const row = $('<div class="order-justification-author-row">').appendTo(footer);
			const identity = $('<span class="text-muted small">')
				.text(`${__("Author")}: `)
				.appendTo(row);
			$("<a>").attr("href", frappe.utils.get_form_link("User", user)).text(name).appendTo(identity);
			const actions = $('<div class="order-justification-author-actions">').appendTo(row);
			actions_by_user.set(user, actions);
			if (erpnext.whatsapp?.can_use_employee_chat?.()) {
				const chat = $('<button type="button" class="btn btn-xs btn-default">')
					.text(__("Start a chat"))
					.appendTo(actions);
				chat.on("click", () => open_chat(user, chat));
			}
		}
		if (!frappe.model.can_read("User")) return;
		frappe
			.xcall("frappe.client.get_list", {
				doctype: "User",
				fields: ["name", "mobile_no", "phone"],
				filters: { name: ["in", [...actions_by_user.keys()]] },
				limit_page_length: actions_by_user.size,
			})
			.then((contacts) => {
				if (!footer[0].isConnected) return;
				for (const contact of contacts) {
					const actions = actions_by_user.get(contact.name);
					const number = messenger_number(contact.mobile_no) || messenger_number(contact.phone);
					if (actions && number) prepend_messenger_links(actions, number);
				}
			})
			.catch(() => {});
	}

	function messenger_number(phone) {
		if (!phone || !/^[+\d().\s-]+$/.test(phone)) return "";
		let digits = phone.replace(/\D/g, "");
		if (/^0\d{9}$/.test(digits)) digits = `38${digits}`;
		else if (digits.startsWith("00")) digits = digits.slice(2);
		return /^[1-9]\d{9,14}$/.test(digits) ? digits : "";
	}

	function prepend_messenger_links(actions, number) {
		const channels = [
			[__("Telegram"), "paper-plane", `https://t.me/+${number}`],
			[__("WhatsApp"), "whatsapp", `https://wa.me/${number}`],
			[__("Viber"), "phone", `viber://chat?number=%2B${number}`],
		];
		actions.prepend(
			...channels.map(([label, icon, href]) =>
				$('<a class="btn btn-xs btn-default" target="_blank" rel="noopener noreferrer">')
					.attr({ href })
					.text(` ${label}`)
					.prepend($('<i aria-hidden="true">').addClass(`fa fa-${icon}`))
			)
		);
	}

	async function open_chat(user, button) {
		button.prop("disabled", true);
		try {
			const thread = await frappe.xcall("erpnext.crm.page.employee_chat.employee_chat.create_thread", {
				participant_users: JSON.stringify([user]),
			});
			const bubble = erpnext.whatsapp.bubble;
			if (bubble) {
				if (!bubble.open || bubble.active_key !== "personal") bubble.open_source("personal");
				await bubble.refresh();
				await bubble.open_thread(thread.name);
			} else {
				frappe.route_options = { thread: thread.name };
				await frappe.set_route("employee-chat");
				await frappe.pages["employee-chat"]?.chat_view?.open_new(thread.name);
			}
		} catch {
			frappe.msgprint(__("Failed to open chat"));
		} finally {
			button.prop("disabled", false);
		}
	}

	async function inherit_from_invoice(frm) {
		if (!frm.get_field(fieldname)) return;
		const { doc } = frm;
		const invoice = doc.reference_doctype === "Purchase Invoice" && doc.reference_name;
		const company = doc.company;
		const request = Symbol();
		pending_references.set(doc, request);
		if (invoice && company) {
			const values = await frappe.xcall(
				"erpnext.buying.order_justification.get_invoice_justification",
				{ invoice, company }
			);
			if (frm.doc !== doc || pending_references.get(doc) !== request) return;
			if (values?.[fieldname]) {
				await frm.set_value(values);
				refresh(frm);
				return;
			}
		}
		if (Number(doc[inherited]))
			await frm.set_value({ [fieldname]: null, [authors]: null, [inherited]: 0 });
		refresh(frm);
	}

	for (const doctype of [
		"Material Request",
		"Consolidated Purchase Order",
		"Purchase Invoice",
		"Payment Request",
	]) {
		frappe.ui.form.on(doctype, { refresh, after_workflow_action: refresh });
	}
	frappe.ui.form.on("Material Request", { material_request_type: refresh });
	frappe.ui.form.on("Payment Request", {
		payment_request_type: refresh,
		reference_doctype: inherit_from_invoice,
		reference_name: inherit_from_invoice,
		company: inherit_from_invoice,
	});
})();
