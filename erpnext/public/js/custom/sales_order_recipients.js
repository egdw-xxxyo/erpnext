(() => {
	const defaults_method = "erpnext.selling.doctype.sales_order.order_setup.get_default_recipients";
	const mounts = new WeakMap();
	const contact_cache = new Map();

	function rows(frm) {
		return frm.doc.update_recipients || [];
	}

	function can_edit(frm) {
		return frm.get_field("update_recipients")?.get_status() === "Write" && !Number(frm.doc.docstatus);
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
				bubble.open_thread(thread.name);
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

	function add_recipient(frm) {
		const doc = frm.doc;
		const dialog = new frappe.ui.Dialog({
			title: __("Add Update Recipient"),
			fields: [
				{
					fieldtype: "Link",
					options: "User",
					fieldname: "user",
					label: __("User"),
					reqd: 1,
					get_query: () => ({
						filters: {
							enabled: 1,
							user_type: "System User",
							name: ["not in", ["Guest", ...rows(frm).map((row) => row.user)]],
						},
					}),
				},
			],
			primary_action_label: __("Add"),
			primary_action: ({ user }) => {
				if (frm.doc !== doc || !can_edit(frm) || rows(frm).some((row) => row.user === user)) return;
				frm.add_child("update_recipients", { user });
				frm.refresh_field("update_recipients");
				dialog.hide();
				render(frm);
			},
		});
		dialog.show();
	}

	function render(frm) {
		const mount = mounts.get(frm);
		const field = frm.get_field("update_recipients");
		if (!mount || !field || field.get_status() === "None") return;
		const doc = frm.doc;
		const editable = can_edit(frm);
		const { messenger_number, append_messenger_buttons } = erpnext.sales_order_form;
		mount.empty();
		const recipients = rows(frm).filter((row) => row.user);

		for (const row of recipients) {
			const user = row.user;
			const contact = contact_cache.get(user);
			const profile = frappe.user_info(user);
			const phone = contact?.mobile_no || contact?.phone;
			const number = messenger_number(phone || "");
			const card = $('<article class="procurement-created-card sales-order-recipient-card">').appendTo(
				mount
			);
			const identity = $("<div>").appendTo(card);
			identity.append(
				erpnext.entity.html({
					name: contact?.full_name || profile.fullname || user,
					image: profile.image,
					key: user,
				})
			);
			const phone_line = $('<div class="sales-order-recipient-phone text-muted">').appendTo(identity);
			if (number) $("<a>").attr("href", `tel:+${number}`).text(phone).appendTo(phone_line);
			else if (contact !== undefined || !frappe.model.can_read("User")) {
				phone_line.text(
					contact ? __("Contact phone is not specified") : __("Contact phone is unavailable")
				);
			}

			const actions = $(
				'<div class="procurement-supplier-actions sales-order-recipient-actions">'
			).appendTo(card);
			if (number) append_messenger_buttons(actions, number);
			if (user !== frappe.session.user && erpnext.whatsapp?.can_use_employee_chat?.()) {
				const chat = $('<button type="button" class="btn btn-xs btn-default">')
					.text(__("Open chat"))
					.appendTo(actions);
				chat.on("click", () => open_chat(user, chat));
			}
			if (editable) {
				const label = __("Remove Update Recipient");
				$('<button type="button" class="btn btn-xs btn-default">')
					.attr({ title: label, "aria-label": label })
					.html(frappe.utils.icon("trash-2", "sm"))
					.on("click", () => {
						if (frm.doc !== doc || !can_edit(frm)) return;
						frappe.model.clear_doc(row.doctype, row.name);
						frm.dirty();
						frm.refresh_field("update_recipients");
						render(frm);
					})
					.appendTo(actions);
			}
		}

		if (!recipients.length)
			$('<p class="text-muted m-0">').text(__("No update recipients selected")).appendTo(mount);
		if (editable) {
			$('<button type="button" class="btn btn-sm btn-default sales-order-recipient-add">')
				.text(` ${__("Add Update Recipient")}`)
				.prepend(frappe.utils.icon("plus", "sm"))
				.on("click", () => add_recipient(frm))
				.appendTo(mount);
		}

		const missing = [...new Set(recipients.map((row) => row.user))].filter(
			(user) => !contact_cache.has(user)
		);
		if (missing.length && frappe.model.can_read("User")) {
			for (const user of missing) contact_cache.set(user, undefined);
			frappe
				.xcall("frappe.client.get_list", {
					doctype: "User",
					filters: { name: ["in", missing] },
					fields: ["name", "full_name", "mobile_no", "phone"],
					limit_page_length: missing.length,
				})
				.then((contacts) => {
					const by_user = new Map(contacts.map((contact) => [contact.name, contact]));
					for (const user of missing) contact_cache.set(user, by_user.get(user) || null);
				})
				.catch(() => {
					for (const user of missing) contact_cache.set(user, null);
				})
				.finally(() => {
					if (frm.doc === doc) render(frm);
				});
		}
	}

	function apply(frm, enabled) {
		const field = frm.get_field("update_recipients");
		const existing = mounts.get(frm);
		existing?.remove();
		mounts.delete(frm);
		field?.$wrapper.toggleClass("sales-order-update-recipients-native", Boolean(enabled));
		if (!enabled || !field || field.get_status() === "None") return;
		const mount = $('<div class="sales-order-update-recipients">').insertBefore(field.$wrapper);
		mounts.set(frm, mount);
		render(frm);
	}

	frappe.ui.form.on("Sales Order", {
		async onload(frm) {
			if (
				!frm.is_new() ||
				!frm.has_perm("create") ||
				!frm.get_field("update_recipients") ||
				frm.doc.update_recipients_initialized
			)
				return;
			const doc = frm.doc;
			if (!rows(frm).length) {
				const users = await frappe.xcall(defaults_method);
				if (frm.doc !== doc || !frm.is_new()) return;
				if (!rows(frm).length) {
					for (const user of users) frm.add_child("update_recipients", { user });
				}
			}
			doc.update_recipients_initialized = 1;
			frm.refresh_field("update_recipients");
			render(frm);
		},
	});

	erpnext.sales_order_recipients = { apply };
})();
