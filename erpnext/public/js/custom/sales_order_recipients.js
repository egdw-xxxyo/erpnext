(() => {
	const groups_method = "erpnext.selling.doctype.sales_order.recipient_groups.get_order_groups";
	const mounts = new WeakMap();
	const group_requests = new WeakMap();
	const contact_cache = new Map();

	function rows(frm) {
		return frm.doc.update_recipients || [];
	}

	function can_edit(frm) {
		return frm.get_field("update_recipients")?.get_status() === "Write" && !Number(frm.doc.docstatus);
	}

	function group_rows(frm) {
		return frm.doc.update_recipient_groups || [];
	}

	function load_groups(frm) {
		const doc = frm.doc;
		if (!group_requests.has(doc)) {
			const args = frm.is_new() ? {} : { sales_order: doc.name };
			const request = frappe.xcall(groups_method, args, "GET").catch((error) => {
				group_requests.delete(doc);
				throw error;
			});
			group_requests.set(doc, request);
		}
		return group_requests.get(doc);
	}

	function recipients_for(frm, groups) {
		const recipients = new Map();
		for (const row of rows(frm)) {
			if (row.user) recipients.set(row.user, { row, groups: [] });
		}
		const selected = new Set(group_rows(frm).map((row) => row.group));
		for (const group of groups) {
			if (!selected.has(group.name)) continue;
			for (const user of group.members) {
				if (!recipients.has(user)) recipients.set(user, { groups: [] });
				recipients.get(user).groups.push(group.group_name);
			}
		}
		return recipients;
	}

	function render_groups(frm, view) {
		const { groups, group_list } = view;
		const doc = frm.doc;
		const selected = new Set(group_rows(frm).map((row) => row.group));
		const field = frm.get_field("update_recipient_groups");
		const editable = can_edit(frm) && field?.get_status() === "Write";
		group_list.empty();
		for (const group of groups) {
			const checked = selected.has(group.name);
			if (!editable && !checked) continue;
			const card = $('<label class="sales-order-group-card sales-order-group-choice">')
				.toggleClass("is-selected", checked)
				.appendTo(group_list);
			$('<input type="checkbox">')
				.prop({ checked, disabled: !editable })
				.appendTo(card)
				.on("change", (event) => {
					if (frm.doc !== doc || !can_edit(frm)) return;
					const row = group_rows(frm).find((entry) => entry.group === group.name);
					if (event.currentTarget.checked && !row) {
						frm.add_child("update_recipient_groups", { group: group.name });
					} else if (!event.currentTarget.checked && row) {
						frappe.model.clear_doc(row.doctype, row.name);
					}
					frm.dirty();
					card.toggleClass("is-selected", event.currentTarget.checked);
					frm.refresh_field("update_recipient_groups");
					render(frm);
				});
			$("<strong>").text(group.group_name).appendTo(card);
			$('<span class="text-muted">')
				.text(__("{0} users", [group.members.length]))
				.appendTo(card);
		}
		if (!group_list.children().length && editable) {
			$('<p class="text-muted m-0">').text(__("No update groups yet")).appendTo(group_list);
		}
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
			frappe.show_alert({ message: __("Failed to open chat"), indicator: "orange" });
		} finally {
			button.prop("disabled", false);
		}
	}

	function add_recipient(frm, view) {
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
							name: ["not in", ["Guest", ...recipients_for(frm, view.groups).keys()]],
						},
					}),
				},
			],
			primary_action_label: __("Add"),
			primary_action: ({ user }) => {
				if (frm.doc !== doc || !can_edit(frm) || recipients_for(frm, view.groups).has(user)) return;
				frm.add_child("update_recipients", { user });
				frm.dirty();
				frm.refresh_field("update_recipients");
				dialog.hide();
				render(frm);
			},
		});
		erpnext.utils.show_single_use_dialog(dialog);
	}

	function render(frm) {
		const view = mounts.get(frm);
		const field = frm.get_field("update_recipients");
		if (!view || !field || field.get_status() === "None") return;
		const { contacts: mount, groups } = view;
		const doc = frm.doc;
		const editable = can_edit(frm);
		const { messenger_number, append_messenger_buttons } = erpnext.sales_order_form;
		mount.empty();
		const recipients = recipients_for(frm, groups);

		for (const [user, { row, groups: sources }] of recipients) {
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
			if (sources.length) {
				$('<div class="sales-order-recipient-phone text-muted">')
					.text(sources.join(", "))
					.appendTo(identity);
			}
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
			if (editable && row) {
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

		if (!recipients.size)
			$('<p class="text-muted m-0">').text(__("No update recipients selected")).appendTo(mount);

		const missing = [...recipients.keys()].filter((user) => !contact_cache.has(user));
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
		const groups_field = frm.get_field("update_recipient_groups");
		const existing = mounts.get(frm);
		existing?.root.remove();
		mounts.delete(frm);
		field?.$wrapper.toggleClass("sales-order-update-recipients-native", Boolean(enabled));
		groups_field?.$wrapper.toggleClass("sales-order-update-recipients-native", Boolean(enabled));
		if (!enabled || !field || field.get_status() === "None") return;
		const root = $('<div class="sales-order-update-recipients">').insertBefore(field.$wrapper);
		const group_list = $('<div class="sales-order-group-list">').appendTo(root);
		const view = { root, group_list, groups: [] };
		if (can_edit(frm)) {
			$('<button type="button" class="btn btn-sm btn-default sales-order-group-action">')
				.append(frappe.utils.icon("plus", "sm"), document.createTextNode(__("Add Update Recipient")))
				.on("click", () => add_recipient(frm, view))
				.appendTo(root);
		}
		view.contacts = $('<div class="sales-order-update-recipients">').appendTo(root);
		mounts.set(frm, view);
		render(frm);
		if (!groups_field || groups_field.get_status() === "None") return;
		group_list.text(__("Loading..."));
		load_groups(frm)
			.then((groups) => {
				if (mounts.get(frm) !== view) return;
				view.groups = groups;
				render_groups(frm, view);
				render(frm);
			})
			.catch(() => {
				if (mounts.get(frm) === view) group_list.text(__("Could not load update groups"));
			});
	}

	frappe.ui.form.on("Sales Order", {
		async onload(frm) {
			if (
				!frm.is_new() ||
				!frm.has_perm("create") ||
				frm.get_field("update_recipient_groups")?.get_status() !== "Write" ||
				frm.doc.update_recipients_initialized
			)
				return;
			const doc = frm.doc;
			if (!rows(frm).length && !group_rows(frm).length) {
				const groups = await load_groups(frm);
				if (frm.doc !== doc || !frm.is_new()) return;
				if (!rows(frm).length && !group_rows(frm).length) {
					for (const group of groups) {
						if (group.select_by_default)
							frm.add_child("update_recipient_groups", { group: group.name });
					}
				}
			}
			doc.update_recipients_initialized = 1;
			frm.refresh_field("update_recipient_groups");
			render(frm);
		},
	});

	erpnext.sales_order_recipients = { apply };
})();
