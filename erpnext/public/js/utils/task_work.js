// Start / Pause / Stop work on a task and who worked on it for how long.
//
//   erpnext.task_work.load(task)                         -> state
//   erpnext.task_work.controls($wrap, task, state, on_change)   buttons + running timer
//   erpnext.task_work.table($wrap, state)                per person, read only
//
// Used by the Task form and the Project Board task card.

frappe.provide("erpnext.task_work");

(function (W) {
	const API = "erpnext.projects.board.work";
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));

	W.duration = function (hours) {
		const minutes = Math.max(Math.round((hours || 0) * 60), 0);
		const h = Math.floor(minutes / 60);
		const m = minutes % 60;
		if (!h) return __("{0} min", [m]);
		return __("{0} h {1} min", [h, String(m).padStart(2, "0")]);
	};

	const clock = (seconds) => {
		seconds = Math.max(Math.floor(seconds), 0);
		const h = Math.floor(seconds / 3600);
		const m = Math.floor((seconds % 3600) / 60);
		const s = seconds % 60;
		return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
	};

	// Server time against the browser clock, so a skewed laptop clock does not skew the timer.
	const since = (state) => {
		const skew = Date.now() - frappe.datetime.str_to_obj(state.now).getTime();
		return frappe.datetime.str_to_obj(state.working_since).getTime() + skew;
	};

	W.load = (task) => frappe.xcall(`${API}.get`, { task });

	W.controls = function ($wrap, task, state, on_change) {
		const el = $wrap.get(0);
		if (el && el._tw_timer) clearInterval(el._tw_timer);
		const working = !!state.working_since;
		$wrap.html(`<div class="tw-controls">
			${
				working
					? `<span class="tw-clock" title="${esc(__("Working on this task"))}">
						<i class="fa fa-circle tw-live"></i> <span class="tw-time"></span></span>
					<button class="btn btn-xs btn-default" data-tw="pause">
						<i class="fa fa-pause"></i> ${__("Pause work")}</button>
					<button class="btn btn-xs btn-default" data-tw="stop">
						<i class="fa fa-stop"></i> ${__("Stop work")}</button>`
					: `<button class="btn btn-xs btn-primary" data-tw="start">
						<i class="fa fa-play"></i> ${__("Start work")}</button>`
			}
		</div>`);
		if (working) {
			const from = since(state);
			const tick = () => {
				if (!document.body.contains(el)) return clearInterval(el._tw_timer);
				$wrap.find(".tw-time").text(clock((Date.now() - from) / 1000));
			};
			tick();
			el._tw_timer = setInterval(tick, 1000);
		}
		$wrap.find("[data-tw]").on("click", async (e) => {
			const $b = $(e.currentTarget).prop("disabled", true);
			const action = $b.attr("data-tw");
			try {
				// Stopping always says why: the reason lands in the task's Pauses.
				const why = action === "start" ? {} : await W.ask_reason(action, state);
				if (!why) return;
				const next = await frappe.xcall(`${API}.${action}`, { task, ...why });
				W.controls($wrap, task, next, on_change);
				on_change && on_change(next);
			} finally {
				$b.prop("disabled", false);
			}
		});
	};

	// Resolves with {reason_type, comment}, or null when the dialog is closed.
	W.ask_reason = (action, state) => {
		// The last one working may also hold the whole task.
		const me = frappe.session.user;
		const last = !((state && state.people) || []).some((p) => p.working_since && p.user !== me);
		return W.reason_dialog(action, last);
	};

	W.reason_dialog = (action, last) =>
		new Promise((resolve) => {
			let done = false;
			const d = new frappe.ui.Dialog({
				title: action === "stop" ? __("Stop work") : __("Pause work"),
				fields: [
					{
						fieldname: "reason_type",
						label: __("Reason"),
						fieldtype: "Link",
						options: "Task Pause Reason",
						reqd: 1,
						get_query: () => ({ filters: { is_active: 1 } }),
					},
					{
						fieldname: "comment",
						label: __("Comment"),
						fieldtype: "Small Text",
						reqd: 1,
						description: __(
							"Why do you stop working on the task? It is recorded in the task's pauses."
						),
					},
					...(last
						? [
								{
									fieldname: "move_to",
									label: __("Change the task status"),
									fieldtype: "Select",
									options: [
										{ value: "", label: __("Keep In Progress") },
										{ value: "Blocked", label: __("Blocked") },
										{ value: "Awaiting Info", label: __("Awaiting Info") },
									],
									description: __(
										"You are the last one working on this task. If it cannot go on, mark it Blocked or Awaiting Info."
									),
								},
						  ]
						: []),
				],
				primary_action_label: action === "stop" ? __("Stop work") : __("Pause work"),
				primary_action: (values) => {
					done = true;
					d.hide();
					resolve({
						reason_type: values.reason_type,
						comment: values.comment,
						...(values.move_to ? { move_to: values.move_to } : {}),
					});
				},
			});
			d.onhide = () => !done && resolve(null);
			d.show();
		});

	W.table = function ($wrap, state) {
		const people = state.people || [];
		if (!people.length) {
			$wrap.html(
				`<div class="text-muted small">${__("Nobody has logged work on this task yet")}</div>`
			);
			return;
		}
		$wrap.empty();
		new erpnext.DataTable({
			parent: $wrap,
			storage_key: "task-work-people",
			max_height: "360px",
			rows: people,
			columns: [
				{
					key: "full_name",
					label: __("Person"),
					html: (r) =>
						erpnext.entity.user(
							{ user: r.user, full_name: r.full_name, user_image: r.user_image },
							{ size: 20 }
						) +
						(r.working_since
							? ` <span class="tw-now" title="${esc(
									__("Working now")
							  )}"><i class="fa fa-circle tw-live"></i></span>`
							: ""),
					footer: __("Total"),
				},
				{
					key: "hours",
					label: __("Time"),
					align: "right",
					value: (r) => r.hours,
					html: (r) => esc(W.duration(r.hours)),
					footer: esc(W.duration(state.total_hours)),
				},
				{ key: "sessions", label: __("Sessions"), align: "right", value: (r) => r.sessions },
				{
					key: "last",
					label: __("Last Worked"),
					value: (r) => r.last || "",
					html: (r) =>
						r.working_since
							? esc(__("Now"))
							: r.last
							? esc(frappe.datetime.str_to_user(r.last))
							: "",
				},
			],
		});
	};

	if (!document.getElementById("task-work-styles")) {
		$(`<style id="task-work-styles">
			.tw-controls{display:flex;align-items:center;gap:6px;flex-wrap:wrap;}
			.tw-clock{font-variant-numeric:tabular-nums;font-weight:600;font-size:var(--text-sm);}
			.tw-live{color:var(--green-500,#2f9d58);font-size:8px;vertical-align:middle;
				animation:tw-blink 1.6s ease-in-out infinite;}
			@keyframes tw-blink{50%{opacity:.3}}
		</style>`).appendTo(document.head);
	}
})(erpnext.task_work);
