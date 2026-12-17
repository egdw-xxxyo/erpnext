frappe.provide("erpnext.message_log");

erpnext.message_log = Object.assign(erpnext.message_log, {
	METHOD: "/api/method/erpnext.utilities.client_messages.log",
	FLUSH_MS: 3000,
	EMPTY_CHECK_MS: 800,
	TRAIL_SIZE: 20,
	queue: [],
	trail: [],
	timer: null,
	reported_empty: false,

	text(value) {
		if (value == null) return "";
		if (typeof value !== "string") {
			try {
				value = JSON.stringify(value);
			} catch (e) {
				value = String(value);
			}
		}
		return $("<div>").html(value).text().replace(/\s+/g, " ").trim().slice(0, 2000);
	},

	stack() {
		return (new Error().stack || "").split("\n").slice(3, 12).join("\n");
	},

	context() {
		const frm = window.cur_frm;
		return {
			route: frappe.get_route_str ? frappe.get_route_str() : location.pathname,
			doc: frm && frm.doc ? `${frm.doctype}/${frm.docname}` : null,
			at: new Date().toISOString(),
		};
	},

	describe(args) {
		let [msg, title] = args;
		if (typeof msg === "string" && msg.startsWith("{")) {
			try {
				msg = JSON.parse(msg);
			} catch (e) {
				msg = args[0];
			}
		}
		const data = $.isPlainObject(msg) ? msg : { message: msg, title };
		return {
			title: erpnext.message_log.text(data.title),
			message: erpnext.message_log.text(data.message),
			indicator: data.indicator || null,
			kind: data.alert || data.toast ? "alert" : "msgprint",
		};
	},

	is_batch(args) {
		const msg = args[0];
		if (Array.isArray(msg)) return true;
		return $.isPlainObject(msg) && Array.isArray(msg.message) && !msg.as_list && !msg.as_table;
	},

	record(event) {
		const entry = { ...erpnext.message_log.context(), ...event };
		const step = {
			kind: entry.kind,
			title: entry.title,
			message: (entry.message || "").slice(0, 200),
			at: entry.at,
		};
		erpnext.message_log.trail.push(step);
		if (erpnext.message_log.trail.length > erpnext.message_log.TRAIL_SIZE)
			erpnext.message_log.trail.shift();
		erpnext.message_log.queue.push(entry);
		erpnext.message_log.schedule_flush();
	},

	schedule_flush() {
		if (erpnext.message_log.timer) return;
		erpnext.message_log.timer = setTimeout(
			() => erpnext.message_log.flush(),
			erpnext.message_log.FLUSH_MS
		);
	},

	flush() {
		erpnext.message_log.timer = null;
		const events = erpnext.message_log.queue.splice(0);
		if (!events.length || !frappe.session || frappe.session.user === "Guest") return;
		fetch(erpnext.message_log.METHOD, {
			method: "POST",
			keepalive: true,
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": frappe.csrf_token,
			},
			body: JSON.stringify({ events }),
		}).catch(() => {});
	},

	dialog_is_blank() {
		const dialog = frappe.msg_dialog;
		if (!dialog || !dialog.msg_area || !dialog.$wrapper.is(":visible")) return false;
		const area = dialog.msg_area;
		return !area.text().trim() && !area.find("img, iframe, table, input, svg, canvas, video").length;
	},

	check_empty(cause) {
		setTimeout(() => {
			if (!erpnext.message_log.dialog_is_blank()) {
				erpnext.message_log.reported_empty = false;
				return;
			}
			if (erpnext.message_log.reported_empty) return;
			erpnext.message_log.reported_empty = true;
			const modal = frappe.msg_dialog.$wrapper.data("bs.modal");
			erpnext.message_log.record({
				kind: "empty",
				title: erpnext.message_log.text(frappe.msg_dialog.$wrapper.find(".modal-title").text()),
				message: `cause=${cause} shown=${!!(modal && modal._isShown)} transitioning=${!!(
					modal && modal._isTransitioning
				)}`,
				stack: erpnext.message_log.stack(),
				trail: erpnext.message_log.trail.slice(),
			});
		}, erpnext.message_log.EMPTY_CHECK_MS);
	},

	install() {
		const original_msgprint = frappe.msgprint;
		frappe.msgprint = function (...args) {
			if (args[0] && !erpnext.message_log.is_batch(args)) {
				erpnext.message_log.record({
					...erpnext.message_log.describe(args),
					stack: erpnext.message_log.stack(),
				});
			}
			const result = original_msgprint.apply(this, args);
			erpnext.message_log.check_empty("msgprint");
			return result;
		};
		window.msgprint = frappe.msgprint;

		const original_hide = frappe.hide_msgprint;
		frappe.hide_msgprint = function (...args) {
			const was_open = !!(frappe.msg_dialog && frappe.msg_dialog.$wrapper.is(":visible"));
			if (was_open) {
				erpnext.message_log.record({
					kind: "hide",
					message: `instant=${!!args[0]}`,
					stack: erpnext.message_log.stack(),
				});
			}
			const result = original_hide.apply(this, args);
			if (was_open) erpnext.message_log.check_empty("hide_msgprint");
			return result;
		};

		$(document).on("shown.bs.modal", ".modal", () => erpnext.message_log.check_empty("shown"));
		window.addEventListener("pagehide", () => erpnext.message_log.flush());
	},
});

erpnext.message_log.install();
