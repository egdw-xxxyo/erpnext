// Several people as a row of overlapping avatars. A click opens the list: every person as
// an entity chip with a button that opens a direct chat with them.
//
//   erpnext.user_stack.html(users, {size, max, title})
//     users: ids or {user, full_name, user_image}; title: heading of the list
//   erpnext.user_stack.show(users, {title})   // the list on its own
//
// The click is caught before any row or header handler around the stack, so a stack inside
// a clickable row opens the list and not the row.

frappe.provide("erpnext.user_stack");

(function (S) {
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const EC_API = "erpnext.crm.page.employee_chat.employee_chat";

	const person = (u) => {
		const p = typeof u === "string" ? { user: u } : { ...u, user: u.user || u.name };
		const info = (frappe.user_info && frappe.user_info(p.user)) || {};
		return {
			user: p.user,
			full_name: p.full_name || info.fullname || p.user,
			user_image: p.user_image || info.image || null,
		};
	};

	S.html = function (users, opts) {
		opts = opts || {};
		const people = (users || []).filter(Boolean).map(person);
		if (!people.length) return "";
		erpnext.entity.inject_styles();
		S.inject_styles();
		const size = opts.size || 22;
		const max = opts.max || 4;
		const shown = people.length > max ? people.slice(0, max - 1) : people;
		const more = people.length - shown.length;
		const avatars = shown
			.map((p) =>
				erpnext.entity.avatar_html({ name: p.full_name, key: p.user, image: p.user_image }, size)
			)
			.join("");
		const extra = more
			? `<span class="cv-avatar ent-avatar ent-stack-more" style="width:${size}px;height:${size}px;line-height:${size}px;font-size:${Math.round(
					size / 2.6
			  )}px">+${more}</span>`
			: "";
		return `<span class="ent-stack" role="button" tabindex="0"
			data-users="${esc(JSON.stringify(people))}" data-title="${esc(opts.title || "")}"
			title="${esc(people.map((p) => p.full_name).join(", "))}">${avatars}${extra}</span>`;
	};

	S.show = function (users, opts) {
		opts = opts || {};
		const people = (users || []).filter(Boolean).map(person);
		const can_chat = (frappe.boot?.user?.can_read || []).includes("Chat Thread");
		const d = new frappe.ui.Dialog({
			title: opts.title || __("People"),
			fields: [{ fieldtype: "HTML", fieldname: "list" }],
		});
		const render = () => {
			const rows = people.map(person).map(
				(p) => `<div class="ent-stack-row">
					${erpnext.entity.user(p, { size: 32, sub: p.user })}
					${
						can_chat && p.user !== frappe.session.user
							? `<button class="btn btn-xs btn-default ent-stack-chat" data-user="${esc(
									p.user
							  )}">
								<i class="fa fa-comment-o"></i> ${__("Message")}</button>`
							: ""
					}
				</div>`
			);
			d.fields_dict.list.$wrapper.html(
				`<div class="ent-stack-list">${
					rows.join("") || `<div class="text-muted">${__("No people")}</div>`
				}</div>`
			);
		};
		render();
		d.fields_dict.list.$wrapper.on("click", ".ent-stack-chat", async (e) => {
			const user = $(e.currentTarget).attr("data-user");
			const res = await frappe.xcall(`${EC_API}.create_thread`, {
				participant_users: JSON.stringify([user]),
				thread_type: "Direct",
			});
			d.hide();
			frappe.route_options = { thread: res.name };
			frappe.set_route("employee-chat");
		});
		d.fields_dict.list.$wrapper.on("click", "a.ent-link", () => d.hide());
		d.show();
		erpnext.entity.load_users(people.map((p) => p.user)).then((changed) => changed && render());
		return d;
	};

	const open = (el, e) => {
		e.preventDefault();
		e.stopPropagation();
		let users = [];
		try {
			users = JSON.parse(el.getAttribute("data-users") || "[]");
		} catch (err) {
			users = [];
		}
		S.show(users, { title: el.getAttribute("data-title") || "" });
	};

	document.addEventListener(
		"click",
		(e) => {
			const el = e.target.closest && e.target.closest(".ent-stack");
			if (el) open(el, e);
		},
		true
	);
	document.addEventListener(
		"keydown",
		(e) => {
			if (e.key !== "Enter" && e.key !== " ") return;
			const el = e.target.closest && e.target.closest(".ent-stack");
			if (el) open(el, e);
		},
		true
	);

	S.inject_styles = function () {
		if (document.getElementById("ent-stack-styles")) return;
		$(`<style id="ent-stack-styles">
			.ent-stack{display:inline-flex;align-items:center;vertical-align:middle;cursor:pointer;
				border-radius:999px;padding:1px;}
			.ent-stack .ent-avatar{box-shadow:0 0 0 2px var(--card-bg,#fff);}
			.ent-stack .ent-avatar + .ent-avatar{margin-left:-6px;}
			.ent-stack:hover,.ent-stack:focus-visible{background:var(--control-bg);outline:none;}
			.ent-stack-more{background:var(--gray-500,#98a1a9);}
			.cv-header-sub .ent-stack{vertical-align:-3px;padding:0;}
			.ent-stack-list{display:flex;flex-direction:column;gap:10px;}
			.ent-stack-row{display:flex;align-items:center;justify-content:space-between;gap:12px;}
			.ent-stack-row .ent{flex:1;}
		</style>`).appendTo(document.head);
	};
})(erpnext.user_stack);
