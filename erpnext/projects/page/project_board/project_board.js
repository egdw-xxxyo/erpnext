frappe.pages["project-board"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Project Board"),
		single_column: true,
	});
	wrapper.project_board = new ProjectBoard(page);
};

frappe.pages["project-board"].on_page_show = function (wrapper) {
	wrapper.project_board?.show();
};

const PB_API = "erpnext.projects.page.project_board.project_board";
const PB_DAY = 864e5;
const PB_ROW = 34;
const PB_SCALES = { "2W": 40, "3M": 14, "1Y": 3 };
const PB_STATUSES = ["New", "In Progress", "Awaiting Info", "Blocked", "In Review", "Completed", "Cancelled"];
const PB_CLOSED = ["Completed", "Cancelled"];

function pb_legend() {
	const statuses = PB_STATUSES.map(
		(st) =>
			`<span class="pb-lg"><span class="pb-dot pb-st-${pb_slug(st)}"></span>${pb_esc(__(st))}</span>`
	);
	const marks = [
		`<span class="pb-lg"><span class="pb-lg-overrun"></span>${pb_esc(
			__("Longer than estimated")
		)}</span>`,
		`<span class="pb-lg"><i class="fa fa-exclamation-triangle pb-ic-overdue"></i>${pb_esc(
			__("Overdue")
		)}</span>`,
		`<span class="pb-lg"><i class="fa fa-pause-circle pb-ic-paused"></i>${pb_esc(__("Paused"))}</span>`,
		`<span class="pb-lg"><i class="fa fa-flag-checkered pb-req"></i>${pb_esc(
			__("Required to complete the parent task")
		)}</span>`,
	];
	return [...statuses, ...marks].join("");
}

const pb_esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
const pb_utc = (s) => Date.parse(String(s).slice(0, 10) + "T00:00:00Z");
const pb_iso = (ms) => new Date(ms).toISOString().slice(0, 10);
const pb_wall = (s) => Date.parse(String(s).replace(" ", "T").slice(0, 19) + "Z");
const pb_now_wall = () => Date.now() - new Date().getTimezoneOffset() * 60000;
const pb_days = (hours) => __("{0} d", [flt((hours || 0) / 24, 1)]);
const pb_slug = (s) =>
	String(s || "")
		.toLowerCase()
		.replace(/\s+/g, "-");

class ProjectBoard {
	constructor(page) {
		this.page = page;
		this.project = undefined;
		this.projects = [];
		this.picked = new Set();
		this.person_cache = {};
		this.data = null;
		this.req = 0;
		this.collapsed = new Set();
		this.scale = this.stored("pb-scale") || "3M";
		this.modes = { spend: false, time: false, branch: false };
		this.filters = { q: "", status: "", assignee: "", hide_done: 0 };
		this.sel = { a: null, b: null };
		this.range = null;
		this.current = null;
		this.drawer_tab = "description";
		// Edit mode: dragged dates stay here until saved. name -> {s, e} in UTC ms.
		this.edit = false;
		this.pending = {};
		this.make();
	}

	// --- setup ---------------------------------------------------------------------

	make() {
		const page = this.page;
		this.f_projects = page.add_field({
			fieldname: "projects",
			label: __("Show projects"),
			fieldtype: "Button",
			click: () => this.show_projects(),
		});
		this.f_search = page.add_field({ fieldname: "q", label: __("Search"), fieldtype: "Data" });
		this.f_search.$input.on(
			"input",
			frappe.utils.debounce(() => {
				this.filters.q = (this.f_search.get_value() || "").trim().toLowerCase();
				if (this.view === "projects") this.render_projects();
				else this.render();
			}, 250)
		);
		this.f_status = page.add_field({
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: [
				{ value: "", label: __("All") },
				{ value: "open", label: __("Open") },
				{ value: "overdue", label: __("Overdue") },
				{ value: "paused", label: __("Paused") },
				{ value: "completed", label: __("Completed") },
			],
			change: () => {
				this.filters.status = this.f_status.get_value();
				this.render();
			},
		});
		this.f_assignee = page.add_field({
			fieldname: "assignee",
			label: __("Assigned To"),
			fieldtype: "Link",
			options: "User",
			change: () => {
				this.filters.assignee = this.f_assignee.get_value();
				this.render();
				this.render_person();
			},
		});
		this.f_hide_done = page.add_field({
			fieldname: "hide_done",
			label: __("Hide done"),
			fieldtype: "Check",
			change: () => {
				this.filters.hide_done = this.f_hide_done.get_value();
				this.render();
			},
		});

		page.set_primary_action(__("New Task"), () => this.task_dialog({}), "add");
		// Money is behind the PIN: this opens (or closes) it, see projects/board/finance.py.
		this.$sens = page.add_inner_button(__("Show sensitive information"), () => this.toggle_sensitive());
		this.$sens.hide();
		page.add_inner_button(__("Bottlenecks"), () => this.bottlenecks());
		page.add_inner_button(__("Refresh"), () => this.load());
		page.add_menu_item(
			__("Open Project"),
			() => this.project && !this.multi && frappe.set_route("Form", "Project", this.project)
		);

		// Appended, not html(): the page fields above (project picker, filters) live in page.main too.
		page.main.append(`
			<div class="pb">
				<div class="pb-projhead"></div>
				<div class="pb-alerts"></div>
				<div class="pb-projects"></div>
				<div class="pb-toolbar">
					<div class="btn-group pb-zoom">
						${["2W", "3M", "1Y", "Fit"]
							.map(
								(s) =>
									`<button class="btn btn-xs btn-default" data-scale="${s}">${__(
										s
									)}</button>`
							)
							.join("")}
					</div>
					<button class="btn btn-xs btn-default pb-go-today"><i class="fa fa-crosshairs"></i> ${__("Today")}</button>
					<label class="pb-toggle"><input type="checkbox" data-mode="spend"> ${__("Spend")}</label>
					<label class="pb-toggle pb-branch-toggle"><input type="checkbox" data-mode="branch"> ${__(
						"Include subtasks"
					)}</label>
					<label class="pb-toggle"><input type="checkbox" data-mode="time"> ${__("Work / pause time")}</label>
					<button class="btn btn-xs btn-default pb-legend-btn"></button>
					<span class="pb-edit-bar">
						<button class="btn btn-xs btn-default pb-edit-btn"></button>
						<button class="btn btn-xs btn-primary pb-edit-save"></button>
						<button class="btn btn-xs btn-default pb-edit-cancel">${__("Cancel")}</button>
					</span>
					<span class="pb-legend">${pb_legend()}</span>
				</div>
				<div class="pb-scroll"><div class="pb-grid"></div></div>
				<div class="pb-foot"></div>
			</div>
		`);
		this.$root = page.main.find(".pb");
		this.$scroll = this.$root.find(".pb-scroll");
		this.$grid = this.$root.find(".pb-grid");
		this.$drawer = $(`<div class="pb-drawer"></div>`).appendTo(page.main);

		this.$root.on("click", "[data-scale]", (e) => {
			this.scale = $(e.currentTarget).attr("data-scale");
			this.store("pb-scale", this.scale);
			this.render();
			this.scroll_today();
		});
		this.$root.on("click", ".pb-go-today", () => this.scroll_today());
		this.legend = this.stored("pb-legend") === "1";
		this.show_legend();
		this.show_edit();
		this.$root.on("click", ".pb-edit-btn", () => this.set_edit(true));
		this.$root.on("click", ".pb-edit-cancel", () => this.cancel_edit());
		this.$root.on("click", ".pb-edit-save", () => this.save_edit());
		window.addEventListener("beforeunload", (e) => {
			if (Object.keys(this.pending).length) e.preventDefault();
		});
		this.$root.on("click", ".pb-legend-btn", () => {
			this.legend = !this.legend;
			this.store("pb-legend", this.legend ? "1" : "0");
			this.show_legend();
		});
		this.$root.on("change", "[data-mode]", (e) => {
			this.modes[$(e.currentTarget).attr("data-mode")] = e.currentTarget.checked;
			this.render();
		});
		this.$root.on("click", ".pb-sum[data-key]", (e) => {
			const set = this.sum_sets[$(e.currentTarget).attr("data-key")];
			if (set) this.ledger_dialog(set.names, set.title);
		});
		this.bind_grid();

		frappe.realtime.on("project_board_update", (d) => {
			if (d && this.projects.includes(d.project)) this.reload_soon();
		});
		$(window).on("scroll resize", () => this.stick_header());
		this.reload_soon = frappe.utils.debounce(() => this.load(), 800);
		setInterval(() => {
			if (
				document.visibilityState === "visible" &&
				frappe.get_route()[0] === "project-board" &&
				!this.dragging
			)
				this.load();
		}, 60000);
	}

	// The chart is as tall as its tasks, so the page scrolls, not the chart: keep the header in view.
	stick_header() {
		const hdr = this.$grid && this.$grid.find(".pb-hdr").get(0);
		if (!hdr || this.view === "projects") return;
		const box = this.$scroll.get(0).getBoundingClientRect();
		const head = document.querySelector(".page-head");
		const limit = head ? head.getBoundingClientRect().bottom : 48;
		const room = box.height - hdr.offsetHeight - PB_ROW;
		hdr.style.transform = `translateY(${Math.round(
			Math.min(Math.max(limit - box.top, 0), Math.max(room, 0))
		)}px)`;
	}

	show_legend() {
		this.$root.find(".pb-legend").toggle(this.legend);
		this.$root
			.find(".pb-legend-btn")
			.html(`<i class="fa fa-info-circle"></i> ${this.legend ? __("Hide legend") : __("Show legend")}`);
	}

	show_edit() {
		const n = Object.keys(this.pending).length;
		this.$root.toggleClass("pb-editing", this.edit).toggleClass("pb-readonly", !this.edit);
		this.$root
			.find(".pb-edit-btn")
			.toggle(!this.edit)
			.html(`<i class="fa fa-pencil"></i> ${__("Edit mode")}`);
		this.$root
			.find(".pb-edit-save")
			.toggle(this.edit)
			.prop("disabled", !n)
			.html(`<i class="fa fa-check"></i> ${n ? __("Save changes ({0})", [n]) : __("Save changes")}`);
		this.$root.find(".pb-edit-cancel").toggle(this.edit);
	}

	set_edit(on) {
		this.edit = on;
		if (!on) this.pending = {};
		this.show_edit();
		if (this.data) {
			this.index();
			this.render();
		}
	}

	cancel_edit() {
		if (!Object.keys(this.pending).length) return this.set_edit(false);
		frappe.confirm(__("Discard the unsaved date changes?"), () => this.set_edit(false));
	}

	// Stage new dates for one task in edit mode; nothing goes to the server yet.
	stage(name, s, e) {
		const t = this.nodes[name];
		const orig_s = t.exp_start_date ? pb_utc(t.exp_start_date) : null;
		const orig_e = t.exp_end_date ? pb_utc(t.exp_end_date) : orig_s;
		if (s === orig_s && e === orig_e) delete this.pending[name];
		else this.pending[name] = { s, e };
	}

	restage() {
		this.index();
		this.render();
		this.show_edit();
	}

	save_edit() {
		const names = Object.keys(this.pending).filter((n) => this.nodes[n]);
		if (!names.length) return;
		const fmt = (ms) => (ms === null ? "—" : frappe.datetime.str_to_user(pb_iso(ms)));
		const rows = names
			.map((n) => {
				const t = this.nodes[n];
				const was_s = t.exp_start_date ? pb_utc(t.exp_start_date) : null;
				const was_e = t.exp_end_date ? pb_utc(t.exp_end_date) : was_s;
				const p = this.pending[n];
				return {
					name: n,
					subject: t.subject,
					depth: t.depth,
					lft: t.lft,
					was_s,
					was_e,
					s: p.s,
					e: p.e,
				};
			})
			.sort((a, b) => (a.lft || 0) - (b.lft || 0));
		const off = rows.filter((r) => this.holidays[pb_iso(r.s)] || this.holidays[pb_iso(r.e)]).length;
		const d = new frappe.ui.Dialog({
			title: __("Save date changes"),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "list" }],
			primary_action_label: __("Save {0} tasks", [rows.length]),
			primary_action: async () => {
				d.disable_primary_action();
				try {
					await frappe.xcall(`${PB_API}.reschedule_many`, {
						changes: rows.map((r) => ({
							task: r.name,
							exp_start_date: pb_iso(r.s),
							exp_end_date: pb_iso(r.e),
						})),
					});
					d.hide();
					this.pending = {};
					frappe.show_alert({ message: __("Dates saved"), indicator: "green" });
					this.set_edit(false);
					await this.load();
				} finally {
					d.enable_primary_action();
				}
			},
		});
		const $w = d.fields_dict.list.$wrapper;
		if (off) {
			$w.append(
				`<div class="pb-alert">${pb_esc(
					__("{0} tasks start or end on a non-working day", [off])
				)}</div>`
			);
		}
		const $t = $(`<div></div>`).appendTo($w);
		new erpnext.DataTable({
			parent: $t,
			storage_key: "project-board-save-dates",
			max_height: "50vh",
			rows,
			columns: [
				{ key: "subject", label: __("Task"), pin: true, html: (r) => pb_esc(r.subject) },
				{
					key: "was",
					label: __("Was"),
					value: (r) => r.was_s || 0,
					html: (r) => `<span class="text-muted">${fmt(r.was_s)} → ${fmt(r.was_e)}</span>`,
				},
				{
					key: "now",
					label: __("Becomes"),
					value: (r) => r.s,
					html: (r) => `<b>${fmt(r.s)} → ${fmt(r.e)}</b>`,
				},
				{
					key: "shift",
					label: __("Shift", null, "Date shift"),
					align: "right",
					value: (r) => (r.was_s === null ? 0 : (r.s - r.was_s) / PB_DAY),
					html: (r) => {
						if (r.was_s === null) return __("new dates");
						const ds = Math.round((r.s - r.was_s) / PB_DAY);
						const de = Math.round((r.e - r.was_e) / PB_DAY);
						const sign = (v) => `${v > 0 ? "+" : ""}${v}`;
						return ds === de
							? __("{0} d", [sign(ds)])
							: __("start {0} d, end {1} d", [sign(ds), sign(de)]);
					},
				},
			],
		});
		d.show();
	}

	show() {
		const route = frappe.get_route();
		const project = route[1] ? decodeURIComponent(route[1]) : null;
		const last = this.stored("pb-project");
		if (!project && last && this.view !== "projects") {
			frappe.set_route("project-board", last);
			return;
		}
		if (project) this.hide_projects();
		if (project) this.store("pb-project", project);
		const task = frappe.utils.get_query_params().task;
		if (project !== this.project) {
			this.project = project;
			this.projects = project ? project.split(",").filter(Boolean) : [];
			this.edit = false;
			this.pending = {};
			this.show_edit();
			this.sel = { a: null, b: null };
			this.range = null;
			this.close_drawer();
			this.collapsed = new Set(JSON.parse(this.stored(`pb-collapsed:${project}`) || "[]"));
			this.load(true).then(() => task && this.open(task));
		} else if (task) {
			this.open(task);
		}
	}

	stored(key) {
		try {
			return localStorage.getItem(key);
		} catch (e) {
			return null;
		}
	}

	store(key, value) {
		try {
			localStorage.setItem(key, value);
		} catch (e) {
			// storage unavailable: the setting is simply not remembered
		}
	}

	// --- data ----------------------------------------------------------------------

	async load(first) {
		if (!this.project) {
			this.data = null;
			this.$grid.html(`<div class="pb-empty">${__("Pick a project")}</div>`);
			this.$root.find(".pb-alerts, .pb-foot, .pb-projhead").empty();
			this.show_projects();
			return;
		}
		const token = ++this.req;
		let data;
		try {
			const parts = await Promise.all(
				this.projects.map((project) => frappe.xcall(`${PB_API}.get_board`, { project }))
			);
			data = parts.length > 1 ? this.merge(parts) : parts[0];
		} catch (e) {
			// A remembered project that is gone or closed to the user must not reopen every time.
			if (this.stored("pb-project") === this.project) this.store("pb-project", "");
			throw e;
		}
		if (token !== this.req) return;
		this.data = data;
		this.update_sensitive();
		this.page.set_title(
			this.multi
				? __("{0} projects", [this.projects.length])
				: data.project.project_name || data.project.name
		);
		this.index();
		this.render();
		if (first) this.scroll_today();
		if (this.current && this.nodes[this.current]) this.refresh_drawer();
	}

	get locked() {
		return !!(this.data && this.data.finance_locked);
	}

	sensitive_open() {
		const S = erpnext.sensitive_data;
		const until = (S.state && S.state.until) || flt(S.status().until) * 1000;
		return !!(S.status().enabled && until > Date.now());
	}

	update_sensitive() {
		const locked = this.locked;
		if (locked) {
			this.modes.spend = false;
			this.modes.branch = false;
			this.$root.find('[data-mode="spend"], [data-mode="branch"]').prop("checked", false);
		}
		this.$root.find('[data-mode="spend"]').closest("label").toggle(!locked);
		const show = locked ? !!this.data.can_unlock : this.sensitive_open();
		this.$sens
			.toggle(show)
			.html(
				locked
					? `<i class="fa fa-lock"></i> ${__("Show sensitive information")}`
					: `<i class="fa fa-unlock-alt"></i> ${__("Hide sensitive information")}`
			);
	}

	toggle_sensitive() {
		if (this.locked) erpnext.sensitive_data.prompt("reload");
		else erpnext.sensitive_data.lock();
	}

	get multi() {
		return this.projects.length > 1;
	}

	// Several projects on one board: tasks are keyed by name, so the lists simply join.
	merge(parts) {
		const base = parts[0];
		const by_date = {};
		const users = {};
		const team = new Set();
		parts.forEach((p) => {
			p.holidays.forEach((h) => (by_date[h.date] ||= h));
			Object.assign(users, p.users);
			p.team.forEach((u) => team.add(u));
			p.tasks.forEach((t) => (t.project ||= p.project.name));
		});
		return {
			...base,
			project: {
				name: this.project,
				project_name: __("{0} projects", [parts.length]),
				company: base.project.company,
			},
			projects: parts.map((p) => p.project),
			tasks: parts.flatMap((p) => p.tasks),
			dependencies: parts.flatMap((p) => p.dependencies),
			pauses: parts.flatMap((p) => p.pauses),
			users,
			team: [...team].sort(),
			holidays: Object.values(by_date),
			holiday_list: parts.map((p) => p.holiday_list).find(Boolean) || null,
			missing_holiday_years: [...new Set(parts.flatMap((p) => p.missing_holiday_years))],
			can_create: parts.some((p) => p.can_create),
			project_time: null,
		};
	}

	index() {
		const d = this.data;
		this.today = pb_utc(frappe.datetime.get_today());
		this.nodes = {};
		this.kids = {};
		this.roots = [];
		this.pauses_by = {};
		d.tasks.forEach((t) => (this.nodes[t.name] = t));
		d.tasks.forEach((t) => {
			if (t.parent_task && this.nodes[t.parent_task]) (this.kids[t.parent_task] ||= []).push(t.name);
			else this.roots.push(t.name);
		});
		d.pauses.forEach((p) => (this.pauses_by[p.parent] ||= []).push(p));
		this.holidays = {};
		d.holidays.forEach((h) => (this.holidays[h.date] = h));

		let lo = this.today;
		let hi = this.today;
		const walk = (name, depth) => {
			const t = this.nodes[name];
			t.depth = depth;
			// plan_*: the task's own estimate, never stretched. span_*: estimate plus whatever
			// subtasks or the actual finish run past it; the difference is the yellow overrun.
			const pend = this.pending[name];
			let ps = pend ? pend.s : t.exp_start_date ? pb_utc(t.exp_start_date) : null;
			let pe = pend ? pend.e : t.exp_end_date ? pb_utc(t.exp_end_date) : ps;
			if (ps === null && pe !== null) ps = pe;
			let s = ps;
			let e = pe;
			t.branch_spent = flt(t.spent);
			(this.kids[name] || []).forEach((kid) => {
				walk(kid, depth + 1);
				const c = this.nodes[kid];
				t.branch_spent += c.branch_spent;
				if (c.span_s === null) return;
				s = s === null ? c.span_s : Math.min(s, c.span_s);
				e = e === null ? c.span_e : Math.max(e, c.span_e);
			});
			if (ps === null) {
				ps = s;
				pe = e;
			}
			if (pe !== null) {
				const actual =
					t.status === "Completed" && t.completed_on
						? pb_utc(t.completed_on)
						: this.is_done(t)
						? null
						: this.today;
				if (actual !== null && actual > e) e = actual;
			}
			t.plan_s = ps;
			t.plan_e = pe;
			t.span_s = s;
			t.span_e = e;
			t.deadline = pe;
			t.overrun = pe !== null && e > pe ? Math.round((e - pe) / PB_DAY) : 0;
			if (s !== null) lo = Math.min(lo, s);
			if (e !== null) hi = Math.max(hi, e);
		};
		this.roots.forEach((r) => walk(r, 0));
		// The project's own estimate: marked on the timeline, tasks may run outside it.
		const p = d.project;
		this.proj_s = p.expected_start_date ? pb_utc(p.expected_start_date) : null;
		this.proj_e = p.expected_end_date ? pb_utc(p.expected_end_date) : null;
		if (this.proj_s !== null) lo = Math.min(lo, this.proj_s);
		if (this.proj_e !== null) hi = Math.max(hi, this.proj_e);
		this.origin = lo - 7 * PB_DAY;
		this.days = Math.round((hi - this.origin) / PB_DAY) + 45;
	}

	is_done(t) {
		return PB_CLOSED.includes(t.status);
	}

	// Paused by hand, held by status (Awaiting Info / Blocked) or with every assignee away.
	is_held(t) {
		return !!t.custom_is_paused || (t.unavailable || []).length > 0;
	}

	is_overdue(t) {
		return !this.is_done(t) && t.exp_end_date && pb_utc(t.exp_end_date) < this.today;
	}

	is_past_done(t) {
		return this.is_done(t) && (t.span_e === null || t.span_e < this.today);
	}

	subtree(name) {
		const out = [];
		const walk = (n) => {
			out.push(n);
			(this.kids[n] || []).forEach(walk);
		};
		walk(name);
		return out;
	}

	matches(t) {
		const f = this.filters;
		if (f.q && !`${t.subject} ${t.name}`.toLowerCase().includes(f.q)) return false;
		if (f.status === "open" && this.is_done(t)) return false;
		if (f.status === "overdue" && !this.is_overdue(t)) return false;
		if (f.status === "paused" && !this.is_held(t)) return false;
		if (f.status === "completed" && t.status !== "Completed") return false;
		if (f.assignee && !(t.assignees || []).includes(f.assignee)) return false;
		if (f.hide_done && this.is_done(t)) return false;
		return true;
	}

	visible_rows() {
		const f = this.filters;
		const filtering = f.q || f.status || f.assignee || f.hide_done;
		const keep = {};
		const mark = (name) => {
			let k = !filtering || this.matches(this.nodes[name]);
			(this.kids[name] || []).forEach((kid) => {
				if (mark(kid)) k = true;
			});
			keep[name] = k;
			return k;
		};
		this.roots.forEach(mark);
		const rows = [];
		const walk = (name) => {
			if (!keep[name]) return;
			rows.push(this.nodes[name]);
			if (this.collapsed.has(name) && !f.q) return;
			(this.kids[name] || []).forEach(walk);
		};
		if (!this.multi) {
			this.roots.forEach(walk);
			return rows;
		}
		// One block per project, with its own header row.
		this.data.projects.forEach((p) => {
			const roots = this.roots.filter((r) => this.nodes[r].project === p.name && keep[r]);
			if (!roots.length && filtering) return;
			const group = `__grp:${p.name}`;
			const open = !this.collapsed.has(group) || f.q;
			rows.push({
				group: true,
				name: group,
				project: p.name,
				project_name: p.project_name || p.name,
				open: !this.collapsed.has(group),
				count: this.data.tasks.filter((t) => t.project === p.name && !this.is_done(t)).length,
			});
			if (open) roots.forEach(walk);
		});
		return rows;
	}

	// --- rendering -----------------------------------------------------------------

	left_width() {
		return 440 + (this.modes.spend ? 120 : 0) + (this.modes.time ? 130 : 0);
	}

	x(ms) {
		return ((ms - this.origin) / PB_DAY) * this.ppd;
	}

	render() {
		if (!this.data) return;
		this.$root.find(".pb-branch-toggle").toggle(this.modes.spend);
		this.$root
			.find("[data-scale]")
			.removeClass("btn-primary")
			.filter(`[data-scale="${this.scale}"]`)
			.addClass("btn-primary");
		const LEFT = (this.LEFT = this.left_width());
		const view_w = Math.max(this.$scroll.width() - LEFT - 20, 200);
		this.ppd = this.scale === "Fit" ? Math.max(view_w / this.days, 0.5) : PB_SCALES[this.scale];
		const W = Math.ceil(this.days * this.ppd);
		const rows = (this.visible = this.visible_rows());
		this.row_index = {};
		this.tag_end = {};
		rows.forEach((t, i) => (this.row_index[t.name] = i));

		this.$grid.css({ width: LEFT + W, "--pb-left": `${LEFT}px` }).html(`
			${this.header_html(LEFT, W)}
			<div class="pb-body" style="height:${Math.max(rows.length, 1) * PB_ROW}px">
				<div class="pb-ov" style="left:${LEFT}px;width:${W}px">${this.overlay_html(rows.length)}</div>
				${rows.map((t) => this.row_html(t, W)).join("")}
				${rows.length ? "" : `<div class="pb-empty">${__("No tasks yet")}</div>`}
			</div>
		`);
		this.render_selection();
		this.render_alerts();
		this.render_footer();
		this.stick_header();
	}

	header_html(LEFT, W) {
		let months = "";
		let days = "";
		for (let i = 0; i < this.days; i++) {
			const ms = this.origin + i * PB_DAY;
			const d = new Date(ms);
			const x = i * this.ppd;
			if (i === 0 || d.getUTCDate() === 1) {
				months += `<span class="pb-month" style="left:${x}px">${pb_esc(this.month_label(d))}</span>`;
			}
			const label =
				this.ppd >= 16
					? d.getUTCDate()
					: this.ppd >= 5 && d.getUTCDay() === 1
					? d.getUTCDate()
					: null;
			if (label !== null) {
				const cls =
					ms === this.today ? " pb-day-today" : this.holidays[pb_iso(ms)] ? " pb-day-off" : "";
				days += `<span class="pb-day${cls}" style="left:${x}px;width:${Math.max(
					this.ppd,
					18
				)}px">${label}</span>`;
			}
		}
		const extra =
			(this.modes.spend
				? `<span class="pb-col">${
						this.modes.branch ? __("Spent incl. subtasks") : __("Spent")
				  }</span>`
				: "") +
			(this.modes.time ? `<span class="pb-col pb-col-time">${__("Work / pause")}</span>` : "");
		return `
			<div class="pb-row pb-hdr">
				<div class="pb-tree pb-hdr-tree" style="width:${LEFT}px">
					<span class="pb-hdr-title">${__("Task")}</span>
					${
						this.data.can_create
							? `<button class="btn btn-xs btn-link" data-act="new" title="${__("New Task")}">
						<i class="fa fa-plus"></i></button>`
							: ""
					}
					<button class="btn btn-xs btn-link" data-act="expand-all" title="${__("Expand all")}">
						<i class="fa fa-plus-square-o"></i></button>
					<button class="btn btn-xs btn-link" data-act="collapse-all" title="${__("Collapse all")}">
						<i class="fa fa-minus-square-o"></i></button>
					<span class="pb-cols">${extra}</span>
				</div>
				<div class="pb-time pb-hdr-time" style="width:${W}px">
					<div class="pb-months">${months}${this.project_marks()}</div>
					<div class="pb-days">${days}</div>
				</div>
			</div>`;
	}

	project_marks() {
		const tag = (ms, end, label) =>
			ms === null
				? ""
				: `<span class="pb-proj-tag${end ? " pb-proj-tag-end" : ""}" style="left:${this.x(
						end ? ms + PB_DAY : ms
				  )}px" title="${pb_esc(frappe.datetime.str_to_user(pb_iso(ms)))}">${pb_esc(label)}</span>`;
		return tag(this.proj_s, false, __("Project start")) + tag(this.proj_e, true, __("Project end"));
	}

	month_label(d) {
		this._months ||= new Intl.DateTimeFormat(frappe.boot.lang || "uk", {
			month: "long",
			timeZone: "UTC",
		});
		const month = this._months.format(d);
		return `${month.charAt(0).toUpperCase()}${month.slice(1)} ${d.getUTCFullYear()}`;
	}

	overlay_html() {
		let html = "";
		const lo = pb_iso(this.origin);
		Object.values(this.holidays).forEach((h) => {
			if (h.date < lo) return;
			const x = this.x(pb_utc(h.date));
			html += `<div class="pb-hol${h.weekly_off ? " pb-hol-weekly" : ""}${h.half ? " pb-hol-half" : ""}"
				style="left:${x}px;width:${this.ppd}px" title="${pb_esc(h.description || __("Holiday"))}"></div>`;
		});
		const now = new Date();
		const frac = (now.getHours() * 60 + now.getMinutes()) / 1440;
		const mark = (ms, end, label) =>
			ms === null
				? ""
				: `<div class="pb-proj-line" style="left:${this.x(end ? ms + PB_DAY : ms)}px" title="${pb_esc(
						`${label}: ${frappe.datetime.str_to_user(pb_iso(ms))}`
				  )}"></div>`;
		html += mark(this.proj_s, false, __("Project start"));
		html += mark(this.proj_e, true, __("Project end"));
		html += `<div class="pb-now" style="left:${this.x(this.today) + frac * this.ppd}px"
			title="${__("Now")}"></div>`;
		html += `<div class="pb-outlines"></div><svg class="pb-deps"></svg>`;
		return html;
	}

	group_html(g, W) {
		return `
			<div class="pb-row pb-grp" data-grp="${pb_esc(g.name)}">
				<div class="pb-tree" style="width:${this.LEFT}px">
					<span class="pb-caret"><i class="fa fa-caret-${g.open ? "down" : "right"}"></i></span>
					<b class="pb-subj">${pb_esc(g.project_name)}</b>
					<span class="text-muted small">${pb_esc(g.project)}</span>
					<span class="pb-badge" title="${pb_esc(__("Open tasks"))}">${g.count}</span>
				</div>
				<div class="pb-time" style="width:${W}px"></div>
			</div>`;
	}

	row_html(t, W) {
		if (t.group) return this.group_html(t, W);
		const kids = this.kids[t.name] || [];
		const collapsed = this.collapsed.has(t.name);
		const cls = [
			"pb-row",
			this.is_past_done(t) ? "pb-past-done" : "",
			this.is_overdue(t) ? "pb-overdue" : "",
			this.is_held(t) ? "pb-is-paused" : "",
			t.name === this.current ? "pb-open" : "",
		].join(" ");
		const caret = kids.length
			? `<span class="pb-caret" data-act="toggle" title="${
					collapsed ? __("Show subtasks") : __("Hide subtasks")
			  }">
				<i class="fa fa-caret-${collapsed ? "right" : "down"}"></i></span>`
			: `<span class="pb-caret"></span>`;
		const users = this.data.users;
		const people = erpnext.user_stack.html(
			(t.assignees || []).map((u) => ({
				user: u,
				full_name: users[u]?.full_name,
				user_image: users[u]?.user_image,
			})),
			{ size: 20, max: 3, title: t.subject }
		);
		const badges = [];
		if (t.in_parent_dod) {
			const parent = this.nodes[t.parent_task];
			badges.push(
				`<span class="pb-req" title="${pb_esc(
					__("Required to complete {0}", [parent ? parent.subject : t.parent_task])
				)}"><i class="fa fa-flag-checkered"></i></span>`
			);
		}
		if (t.custom_dod_total) {
			const ok = t.custom_dod_done === t.custom_dod_total;
			badges.push(`<span class="pb-badge${ok ? " pb-badge-ok" : ""}" title="${__(
				"Definition of Done"
			)}">
				<i class="fa fa-check-square-o"></i> ${t.custom_dod_done}/${t.custom_dod_total}</span>`);
		}
		// Its own fixed-width cell, so the counts line up down the tree and "99+" always fits.
		let chat = "";
		if (t.chat.unread) {
			chat = `<span class="pb-badge pb-unread" data-act="chat" title="${__("Unread messages")}">
				<i class="fa fa-comment"></i> ${t.chat.unread > 99 ? "99+" : t.chat.unread}</span>`;
		} else if (t.chat.total) {
			chat = `<span class="pb-badge pb-chat" data-act="chat" title="${__("Chat")}">
				<i class="fa fa-comment-o"></i> ${t.chat.total > 99 ? "99+" : t.chat.total}</span>`;
		}
		if ((t.working || []).length) {
			badges.push(
				`<i class="fa fa-play-circle pb-ic-working" title="${pb_esc(
					__("Working now: {0}", [t.working.map((u) => this.user_name(u)).join(", ")])
				)}"></i>`
			);
		}
		if (this.is_held(t))
			badges.push(`<i class="fa fa-pause-circle pb-ic-paused pb-why" data-act="why"
				title="${__("Paused")}"></i>`);
		if (t.overrun && !this.is_overdue(t)) {
			badges.push(
				`<i class="fa fa-clock-o pb-ic-overrun pb-why" data-act="why"
					title="${pb_esc(this.overrun_text(t))}"></i>`
			);
		}
		if (this.is_overdue(t)) {
			badges.push(`<i class="fa fa-exclamation-triangle pb-ic-overdue pb-why" data-act="why"
				title="${__("Overdue: deadline {0}", [
					frappe.datetime.str_to_user(String(t.exp_end_date).slice(0, 10)),
				])}"></i>`);
		}
		const cur = this.data.currency;
		let cols = "";
		if (this.modes.spend) {
			const v = this.modes.branch ? t.branch_spent : t.spent;
			cols += `<span class="pb-col">${v ? format_currency(v, cur, 0) : "—"}</span>`;
		}
		if (this.modes.time) {
			const total = t.work_hours + t.pause_hours;
			const share = total ? t.pause_hours / total : 0;
			cols += `<span class="pb-col pb-col-time" title="${__("Pause share {0}%", [
				Math.round(share * 100),
			])}">
				${pb_days(t.work_hours)} / <b style="color:${this.share_color(share)}">${pb_days(t.pause_hours)}</b></span>`;
		}
		const add = this.data.can_create
			? `<button class="btn btn-xs pb-add" data-act="add" title="${__(
					"Add subtask"
			  )}"><i class="fa fa-plus"></i></button>`
			: "";
		return `
			<div class="${cls}" data-name="${pb_esc(t.name)}">
				<div class="pb-tree" style="width:${this.LEFT}px;padding-right:${10 + t.depth * 6}px">
					<span class="pb-indent" style="width:${t.depth * 16}px"></span>
					${caret}
					<span class="pb-dot pb-st-${pb_slug(t.status)}" title="${pb_esc(__(t.status))}"></span>
					<span class="pb-subj" data-act="info" title="${pb_esc(t.subject)}">${pb_esc(t.subject)}</span>
					<span class="pb-chatcol">${chat}</span>
					<span class="pb-badges">${badges.join("")}</span>
					<span class="pb-people">${people}</span>
					<span class="pb-inv-btn" data-act="people" title="${pb_esc(
						__("Who works on it and how much")
					)}"><i class="fa fa-bar-chart"></i></span>
					${add}
					<span class="pb-cols">${cols}</span>
				</div>
				<div class="pb-time" style="width:${W}px">${this.bar_html(t, kids.length > 0)}</div>
			</div>`;
	}

	progress(t) {
		if (t.custom_dod_total) return (t.custom_dod_done / t.custom_dod_total) * 100;
		return t.status === "Completed" ? 100 : flt(t.progress);
	}

	bar_html(t, group) {
		if (t.plan_s === null) return "";
		const left = this.x(t.plan_s);
		const width = Math.max(((t.plan_e - t.plan_s) / PB_DAY + 1) * this.ppd, 3);
		const pct = this.progress(t);
		const dates = `${frappe.datetime.str_to_user(pb_iso(t.plan_s))} → ${frappe.datetime.str_to_user(
			pb_iso(t.plan_e)
		)}`;
		const parent = t.in_parent_dod && this.nodes[t.parent_task];
		const req = (t.in_parent_dod ? " pb-bar-req" : "") + (this.pending[t.name] ? " pb-bar-changed" : "");
		const title = [
			t.subject,
			dates,
			t.overrun ? this.overrun_text(t) : "",
			t.in_parent_dod ? __("Required to complete {0}", [parent ? parent.subject : t.parent_task]) : "",
		]
			.filter(Boolean)
			.join("\n");
		let overrun = "";
		if (t.overrun) {
			const from = this.x(t.deadline + PB_DAY);
			overrun = `<div class="pb-overrun${group ? " pb-overrun-group" : ""}"
				style="left:${from}px;width:${this.x(t.span_e + PB_DAY) - from}px"></div>`;
		}
		if (group) {
			return `
				<span class="pb-group-label" data-act="info" style="left:${left}px">${pb_esc(t.subject)}</span>
				<div class="pb-bar pb-bar-group pb-bs-${pb_slug(t.status)}${req}" data-name="${pb_esc(t.name)}"
					style="left:${left}px;width:${width}px" title="${pb_esc(title)}">
				</div>
				${overrun}
				<span class="pb-group-pct" style="left:${this.x(t.span_e + PB_DAY) + 6}px">${Math.round(pct)}%</span>`;
		}
		// A name that does not fit goes into a smaller tab stuck to the bar's end, never cut.
		const pct_text = pct ? ` ${Math.round(pct)}%` : "";
		const label = `${pb_esc(t.subject)}${pct ? ` <b class="pb-bar-pct">${pct_text.trim()}</b>` : ""}`;
		const fits = this.text_width(t.subject + pct_text) + 18 <= width;
		if (!fits) {
			// The tab uses a 10px font with 11px of padding; arrows leave from its end.
			this.tag_end[t.name] = left + width + (this.text_width(t.subject + pct_text) * 10) / 11 + 12;
		}
		return `
			<div class="pb-bar pb-bs-${pb_slug(t.status)}${req}" data-name="${pb_esc(t.name)}"
				style="left:${left}px;width:${width}px" title="${pb_esc(title)}">
				<span class="pb-bar-fill" style="width:${pct}%"></span>
				${fits ? `<span class="pb-bar-label">${label}</span>` : ""}
				<i class="pb-h pb-h-l"></i><i class="pb-h pb-h-r"></i>
			</div>
			${overrun}
			${
				fits
					? ""
					: `<span class="pb-bar-tag pb-bs-${pb_slug(t.status)}" data-name="${pb_esc(t.name)}"
						style="left:${left + width - 1}px" title="${pb_esc(title)}">${label}</span>`
			}`;
	}

	text_width(text) {
		if (!this._ctx) {
			this._ctx = document.createElement("canvas").getContext("2d");
			this._ctx.font = `600 11px ${getComputedStyle(document.body).fontFamily}`;
		}
		return this._ctx.measureText(text).width;
	}

	warnings(t) {
		const date = (v) => frappe.datetime.str_to_user(String(v).slice(0, 10));
		const out = [];
		if (this.is_overdue(t)) {
			const late = Math.round((this.today - pb_utc(t.exp_end_date)) / PB_DAY);
			out.push({
				icon: "fa-exclamation-triangle pb-ic-overdue",
				title: __("Overdue"),
				text: __(
					"Expected end date {0} has passed {1} d ago, but the task is still {2}. Complete it or move its end date.",
					[date(t.exp_end_date), late, __(t.status)]
				),
			});
		}
		if (t.overrun) {
			out.push({
				icon: "fa-clock-o pb-ic-overrun",
				title: __("Longer than estimated"),
				text: __(
					"The estimate ends on {0}, but the subtasks or the actual work run until {1}: {2} d longer. The extra time is yellow on the timeline.",
					[frappe.datetime.str_to_user(pb_iso(t.deadline)), date(pb_iso(t.span_e)), t.overrun]
				),
			});
		}
		if ((t.unavailable || []).length) {
			out.push({
				icon: "fa-user-times pb-ic-paused",
				title: __("Nobody is available"),
				text: this.away_lines(t).join("<br>"),
				html: true,
			});
		}
		if (t.custom_is_paused) {
			const open = (this.pauses_by[t.name] || []).filter((p) => !p.resumed_on);
			const lines = open.map((p) =>
				pb_esc(
					__("Since {0}: {1}. {2}", [
						frappe.datetime.str_to_user(p.paused_on),
						p.reason_type || "—",
						p.comment || "",
					])
				)
			);
			out.push({
				icon: "fa-pause-circle pb-ic-paused",
				title: __("Paused"),
				text: lines.join("<br>") || __("The task is paused"),
				html: true,
			});
		}
		return out;
	}

	// "Person: reason (until date)" for a task whose assignees are all on leave or sick.
	away_lines(t) {
		return (t.unavailable || []).map((u) =>
			pb_esc(
				u.until
					? __("{0}: {1}, until {2}", [
							u.employee_name || this.user_name(u.user),
							__(u.reason),
							frappe.datetime.str_to_user(u.until),
					  ])
					: __("{0}: {1}", [u.employee_name || this.user_name(u.user), __(u.reason)])
			)
		);
	}

	show_warnings(name) {
		const t = this.nodes[name];
		if (!t) return;
		const items = this.warnings(t);
		const body = items
			.map(
				(w) => `<div class="pb-warn">
					<i class="fa ${w.icon}"></i>
					<div><b>${pb_esc(w.title)}</b><div>${w.html ? w.text : pb_esc(w.text)}</div></div>
				</div>`
			)
			.join("");
		const d = new frappe.ui.Dialog({
			title: t.subject,
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
			primary_action_label: __("Open task"),
			primary_action: () => {
				d.hide();
				this.select(name, false);
				this.open(name);
			},
		});
		d.fields_dict.body.$wrapper.html(body || __("No warnings"));
		d.show();
	}

	overrun_text(t) {
		return __("Takes {0} d longer than estimated (estimate ends {1})", [
			t.overrun,
			frappe.datetime.str_to_user(pb_iso(t.deadline)),
		]);
	}

	share_color(share) {
		if (share >= 0.5) return "var(--red-600, #d23f3f)";
		if (share >= 0.25) return "var(--orange-600, #e86c13)";
		return "var(--text-muted)";
	}

	assignee_field() {
		const labels = (this.user_labels ||= {});
		Object.entries(this.data.users || {}).forEach(([u, v]) => (labels[u] ||= v.full_name || u));
		return {
			fieldname: "assignees",
			label: __("Assigned To"),
			fieldtype: "MultiSelectPills",
			get_data: async (txt) => {
				const like = `%${txt || ""}%`;
				const rows = await frappe.db.get_list("User", {
					fields: ["name", "full_name"],
					filters: { enabled: 1, user_type: "System User" },
					or_filters: [
						["full_name", "like", like],
						["name", "like", like],
					],
					limit: 20,
				});
				return rows.map((r) => {
					labels[r.name] = r.full_name || r.name;
					return { value: r.name, label: r.full_name || r.name, description: r.name };
				});
			},
		};
	}

	name_pills(fields_dict) {
		const control = fields_dict.assignees;
		if (!control) return;
		control.get_label = (value) => (this.user_labels || {})[value] || value;
		control.$wrapper.addClass("pb-assignees");
		control.set_formatted_input(control.get_value() || []);
	}

	user_name(user) {
		return (this.data.users[user] && this.data.users[user].full_name) || user || "";
	}

	draw_links() {
		const $svg = this.$grid.find(".pb-deps");
		if (!$svg.length) return;
		const idx = this.row_index;
		const mid_y = (name) => idx[name] * PB_ROW + PB_ROW / 2;
		const shown = (t) => t && idx[t.name] !== undefined && t.span_s !== null;
		const followers = new Set(
			this.data.dependencies.filter((d) => shown(this.nodes[d.source])).map((d) => d.target)
		);
		let tree = "";
		let outlines = "";
		// How many expanded group levels a group holds (itself included): outer boxes get more room.
		const levels = {};
		const level = (name) => {
			if (levels[name] !== undefined) return levels[name];
			const kids = this.collapsed.has(name) ? [] : this.kids[name] || [];
			levels[name] = kids.length ? 1 + Math.max(0, ...kids.map(level)) : 0;
			return levels[name];
		};
		Object.entries(this.kids).forEach(([name, kids]) => {
			const g = this.nodes[name];
			if (!shown(g) || this.collapsed.has(name)) return;
			const visible_kids = kids.filter((k) => idx[k] !== undefined);
			if (!visible_kids.length) return;
			const last = Math.max(...this.subtree(name).map((n) => (idx[n] === undefined ? -1 : idx[n])));
			const lv = level(name);
			const pad = 6 + 10 * lv;
			const inset = Math.max(1, 9 - 3 * lv);
			const x0 = this.x(g.span_s) - pad;
			const x1 = this.x(g.span_e + PB_DAY) + pad + 30;
			const top = idx[name] * PB_ROW + 1;
			outlines += `<div class="pb-outline" data-group="${pb_esc(name)}" style="left:${x0}px;width:${
				x1 - x0
			}px;top:${top}px;height:${(last + 1) * PB_ROW - inset - top}px"></div>`;
			const gx = this.x(g.span_s);
			const trunk = x0 + 5;
			const gy = idx[name] * PB_ROW + 22;
			visible_kids.forEach((k) => {
				const c = this.nodes[k];
				if (!shown(c) || followers.has(k)) return;
				tree += `<path class="pb-link-tree${c.in_parent_dod ? " pb-link-req" : ""}" data-a="${pb_esc(
					name
				)}" data-b="${pb_esc(k)}" d="M${gx},${gy} H${trunk} V${mid_y(k)} H${
					this.x(c.span_s) - 2
				}" marker-end="url(#${c.in_parent_dod ? "pb-arrow-req" : "pb-arrow-tree"})"/>`;
			});
		});
		let fs = "";
		this.data.dependencies.forEach((d) => {
			const a = this.nodes[d.source];
			const b = this.nodes[d.target];
			if (!shown(a) || !shown(b)) return;
			// Leaves the right end of the bar (or of its name tab, or of a group's percent label) at
			// the bar's middle. Lands on the top of a task bar, or on its bottom when that bar is
			// higher up; a group bar sits under its name, so the arrow comes into its start instead.
			const group = (n) => (this.kids[n] || []).length > 0;
			const ra = idx[a.name] * PB_ROW;
			const rb = idx[b.name] * PB_ROW;
			const down = rb >= ra;
			const a_end = this.x(a.span_e + PB_DAY);
			const x1 =
				Math.max(
					group(a.name) ? a_end + 10 + this.text_width(`${Math.round(this.progress(a))}%`) : a_end,
					this.tag_end[a.name] || 0
				) + 1;
			const y1 = ra + (group(a.name) ? 23 : 17);
			const bs = this.x(b.span_s);
			const ends = `data-a="${pb_esc(a.name)}" data-b="${pb_esc(b.name)}"`;
			let path;
			if (group(b.name)) {
				const xa = bs - 10;
				const yb = rb + 23;
				path =
					xa >= x1 + 6
						? `M${x1},${y1} H${xa} V${yb} H${bs - 1}`
						: `M${x1},${y1} H${x1 + 8} V${down ? rb : rb + PB_ROW} H${xa} V${yb} H${bs - 1}`;
			} else {
				const x2 = bs + Math.min(10, Math.max((this.x(b.span_e + PB_DAY) - bs) / 2, 2));
				const y2 = rb + (down ? 6 : 28);
				// The next bar starts before this one ends: step out, run along the row border.
				path =
					x2 - x1 >= 8
						? `M${x1},${y1} H${x2} V${y2}`
						: `M${x1},${y1} H${x1 + 8} V${ra + (down ? PB_ROW : 0)} H${x2} V${y2}`;
			}
			fs += `<path class="pb-link-fs" ${ends} d="${path}" marker-end="url(#pb-arrow)"/>`;
		});
		this.$grid.find(".pb-outlines").html(outlines);
		this.hovered = null;
		$svg.attr({ width: this.days * this.ppd, height: this.visible.length * PB_ROW }).html(`
			<defs>
				<marker id="pb-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7"
					orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker>
				<marker id="pb-arrow-tree" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6"
					orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker>
				<marker id="pb-arrow-hl" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7"
					orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker>
				<marker id="pb-arrow-req" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="4" markerHeight="4"
					orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker>
				<marker id="pb-arrow-req-hl" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="4" markerHeight="4"
					orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker>
				<marker id="pb-arrow-tree-hl" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6"
					orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker>
			</defs>${tree}${fs}`);
	}

	highlight(name) {
		if (this.hovered === name) return;
		this.hovered = name;
		this.$grid.find(".pb-hl").removeClass("pb-hl");
		if (!name || !this.nodes[name]) return;
		const chain = new Set();
		for (let cur = name; cur && this.nodes[cur]; cur = this.nodes[cur].parent_task) chain.add(cur);
		this.$grid.find(".pb-outline[data-group]").each((_i, el) => {
			if (chain.has(el.getAttribute("data-group"))) el.classList.add("pb-hl");
		});
		this.$grid.find(".pb-deps path[data-a]").each((_i, el) => {
			const a = el.getAttribute("data-a");
			const b = el.getAttribute("data-b");
			const tree = el.classList.contains("pb-link-tree");
			if (a === name || b === name || (tree && chain.has(b))) el.classList.add("pb-hl");
		});
	}

	render_selection() {
		const $rows = this.$grid.find(".pb-row[data-name]");
		$rows.removeClass("pb-sel-a pb-sel-b pb-in-range");
		const mark = (name, cls) => name && $rows.filter(`[data-name="${CSS.escape(name)}"]`).addClass(cls);
		(this.range || []).forEach((n) => mark(n, "pb-in-range"));
		mark(this.sel.a, "pb-sel-a");
		mark(this.sel.b, "pb-sel-b");
		this.draw_links();
	}

	// The list of projects instead of the task list: search, unread chats first.
	async show_projects() {
		this.view = "projects";
		this.close_drawer();
		this.$root.addClass("pb-view-projects");
		this.$root.find(".pb-projects").html(`<div class="text-muted">${__("Loading")}...</div>`);
		this.project_list = await frappe.xcall(`${PB_API}.get_projects`);
		if (this.view === "projects") this.render_projects();
	}

	hide_projects() {
		this.view = "board";
		this.$root.removeClass("pb-view-projects");
	}

	render_projects() {
		const $p = this.$root.find(".pb-projects");
		const opts = this.project_opts || (this.project_opts = { unread: false, closed: false });
		const q = this.filters.q;
		const rows = (this.project_list || [])
			.filter((r) => (opts.closed ? true : !["Completed", "Cancelled"].includes(r.status)))
			.filter((r) => (opts.unread ? r.chat_unread > 0 : true))
			.filter((r) => !q || `${r.name} ${r.project_name || ""}`.toLowerCase().includes(q))
			.sort((a, b) => b.chat_unread - a.chat_unread);
		$p.html(`<div class="pb-projects-bar">
			<label class="pb-toggle"><input type="checkbox" data-popt="unread" ${opts.unread ? "checked" : ""}>
				${__("With unread messages")}</label>
			<label class="pb-toggle"><input type="checkbox" data-popt="closed" ${opts.closed ? "checked" : ""}>
				${__("Show closed")}</label>
			<span class="text-muted small">${__("{0} projects", [rows.length])}</span>
			<button class="btn btn-xs btn-primary pb-open-picked"></button>
		</div><div class="pb-projects-table"></div>`);
		const picked_btn = () => {
			const n = this.picked.size;
			$p.find(".pb-open-picked")
				.toggle(n > 0)
				.html(`<i class="fa fa-object-group"></i> ${pb_esc(__("Show selected: {0}", [n]))}`);
		};
		picked_btn();
		$p.find(".pb-open-picked").on("click", () => {
			this.hide_projects();
			frappe.set_route("project-board", [...this.picked].join(","));
		});
		$p.off("change.pick").on("change.pick", "[data-pick]", (e) => {
			const name = $(e.currentTarget).attr("data-pick");
			if (e.currentTarget.checked) this.picked.add(name);
			else this.picked.delete(name);
			picked_btn();
		});
		$p.find("[data-popt]").on("change", (e) => {
			opts[$(e.currentTarget).attr("data-popt")] = e.currentTarget.checked;
			this.render_projects();
		});
		const chat = (r) => {
			if (r.chat_unread)
				return `<span class="pb-badge pb-unread"><i class="fa fa-comment"></i> ${
					r.chat_unread > 99 ? "99+" : r.chat_unread
				}</span>`;
			if (r.chat_total)
				return `<span class="pb-badge pb-chat"><i class="fa fa-comment-o"></i> ${
					r.chat_total > 99 ? "99+" : r.chat_total
				}</span>`;
			return "";
		};
		if (!rows.length) {
			$p.find(".pb-projects-table").html(`<div class="pb-empty">${__("No projects")}</div>`);
			return;
		}
		new erpnext.DataTable({
			parent: $p.find(".pb-projects-table"),
			storage_key: "project-board-projects",
			max_height: "70vh",
			rows,
			on_row_click: (r) => {
				this.hide_projects();
				if (r.name !== this.project) frappe.set_route("project-board", r.name);
				else this.load();
			},
			columns: [
				{
					key: "picked",
					label: "",
					sortable: false,
					html: (r) =>
						`<input type="checkbox" data-pick="${pb_esc(r.name)}" ${
							this.picked.has(r.name) ? "checked" : ""
						} title="${pb_esc(__("Select several projects"))}">`,
				},
				{
					key: "project_name",
					label: __("Project"),
					pin: true,
					html: (r) =>
						`<b>${pb_esc(r.project_name || r.name)}</b> <span class="text-muted small">${pb_esc(
							r.name
						)}</span>`,
				},
				{
					key: "chat_unread",
					label: __("Chat"),
					value: (r) => r.chat_unread * 1000 + r.chat_total,
					html: chat,
				},
				{ key: "status", label: __("Status"), html: (r) => pb_esc(__(r.status)) },
				{
					key: "percent_complete",
					label: __("% Complete"),
					align: "right",
					value: (r) => flt(r.percent_complete),
					html: (r) => `${Math.round(flt(r.percent_complete))}%`,
				},
				{
					key: "open_tasks",
					label: __("Open tasks"),
					align: "right",
					value: (r) => r.open_tasks,
					html: (r) => `${r.open_tasks} / ${r.tasks}`,
				},
				{
					key: "expected_end_date",
					label: __("Expected End Date"),
					value: (r) => r.expected_end_date || "",
					html: (r) =>
						pb_esc(r.expected_end_date ? frappe.datetime.str_to_user(r.expected_end_date) : ""),
				},
			],
		});
	}

	render_alerts() {
		const d = this.data;
		this.$root.find(".pb-projhead").html(
			this.multi
				? `<span class="pb-projname">${pb_esc(d.project.project_name)}</span>
				${d.projects
					.map(
						(p) =>
							`<a class="pb-task-chip" href="/desk/project-board/${encodeURIComponent(p.name)}"
								title="${pb_esc(p.name)}">${pb_esc(p.project_name || p.name)}</a>`
					)
					.join("")}`
				: `<span class="pb-projname">${pb_esc(d.project.project_name || d.project.name)}</span>
			<a class="text-muted small" href="${pb_esc(frappe.utils.get_form_link("Project", d.project.name))}">${pb_esc(
						d.project.name
				  )}</a>`
		);
		this.render_person();
		const link = (doctype, name, label) =>
			`<a href="${pb_esc(
				name ? frappe.utils.get_form_link(doctype, name) : `/app/${frappe.router.slug(doctype)}`
			)}">${pb_esc(label || name)}</a>`;
		const alerts = [];
		if (!d.holiday_list) {
			alerts.push(
				pb_esc(__("The company has no default holiday list: time counts calendar days.")) +
					" " +
					(d.project.company
						? link("Company", d.project.company, __("Set it in company {0}", [d.project.company]))
						: link("Holiday List", null, __("Holiday Lists")))
			);
		} else if (d.missing_holiday_years.length) {
			alerts.push(
				__("Holiday list {0} is not configured for {1}", [
					link("Holiday List", d.holiday_list),
					pb_esc(d.missing_holiday_years.join(", ")),
				]) +
					" · " +
					link("Holiday List", null, __("All holiday lists"))
			);
		}
		if (this.proj_e !== null) {
			const late = d.tasks.filter(
				(t) => !this.is_done(t) && t.span_e !== null && t.span_e > this.proj_e
			);
			if (late.length) {
				alerts.push(
					__("{0} open tasks run past the project end date {1}", [
						late.length,
						link("Project", d.project.name, frappe.datetime.str_to_user(pb_iso(this.proj_e))),
					])
				);
			}
		}
		this.$root
			.find(".pb-alerts")
			.html(
				alerts.map((a) => `<div class="pb-alert"><i class="fa fa-calendar"></i> ${a}</div>`).join("")
			);
	}

	// With a person picked: a button that opens every project they work in on one board.
	async render_person() {
		const user = this.filters.assignee;
		const $head = this.$root.find(".pb-projhead");
		$head.find(".pb-person-btn").remove();
		if (!user || this.multi || !this.data) return;
		const cache = this.person_cache;
		const list = await (cache[user] ||= frappe.xcall(`${PB_API}.get_person_projects`, { user }));
		if (this.filters.assignee !== user || this.multi) return;
		const names = list.map((p) => p.name);
		if (!this.projects.every((p) => names.includes(p)) && this.projects.length)
			names.push(...this.projects);
		const all = [...new Set(names)];
		if (all.length < 2) return;
		$head.find(".pb-person-btn").remove();
		$(`<button class="btn btn-xs btn-default pb-person-btn"><i class="fa fa-object-group"></i>
			${pb_esc(__("All projects of {0}: {1}", [this.user_name(user), all.length]))}</button>`)
			.on("click", () => frappe.set_route("project-board", all.join(",")))
			.appendTo($head);
	}

	render_footer() {
		if (this.locked) {
			this.sum_sets = {};
			this.$root.find(".pb-foot").empty();
			return;
		}
		const cur = this.data.currency;
		const money = (v) => format_currency(v, cur, 0);
		const sum = (names) => names.reduce((s, n) => s + flt(this.nodes[n] && this.nodes[n].spent), 0);
		const all = this.data.tasks.map((t) => t.name);
		const visible = this.visible.filter((t) => !t.group).map((t) => t.name);
		this.sum_sets = {
			visible: { names: visible, title: __("Visible tasks") },
			project: { names: all, title: this.multi ? __("All projects") : __("Project") },
		};
		const parts = [
			`<span class="pb-sum" data-key="visible">${__("Visible")}: <b>${money(sum(visible))}</b></span>`,
			`<span class="pb-sum" data-key="project">${
				this.multi ? __("All projects") : __("Project")
			}: <b>${money(sum(all))}</b></span>`,
		];
		const a = this.sel.a && this.nodes[this.sel.a];
		if (a) {
			const names = this.subtree(a.name);
			this.sum_sets.branch = { names, title: a.subject };
			parts.push(`<span class="pb-sum" data-key="branch">${__("Branch {0}", [pb_esc(a.subject)])}:
				<b>${money(sum(names))}</b> · ${__("work")} ${pb_days(a.work_hours)} · ${__("pause")}
				${pb_days(a.pause_hours)}</span>`);
			this.sum_sets.node = { names: [a.name], title: a.subject };
			parts.push(
				`<span class="pb-sum" data-key="node">${__("Task only")}: <b>${money(
					flt(a.spent)
				)}</b></span>`
			);
		}
		if (this.range) {
			const first = this.nodes[this.range[0]];
			const last = this.nodes[this.range[this.range.length - 1]];
			const title = `${first.subject} → ${last.subject}`;
			this.sum_sets.range = { names: this.range, title };
			parts.push(`<span class="pb-sum pb-sum-range" data-key="range">${__("Range {0}", [
				pb_esc(title),
			])}:
				<b>${money(sum(this.range))}</b> · ${__("{0} tasks", [this.range.length])}</span>`);
		}
		this.$root.find(".pb-foot").html(parts.join(""));
	}

	scroll_today() {
		if (!this.data) return;
		const view = this.$scroll.width() - this.LEFT;
		this.$scroll.scrollLeft(Math.max(this.x(this.today) - view / 3, 0));
	}

	// --- interaction ----------------------------------------------------------------

	bind_grid() {
		this.$grid.on("click", "[data-act]", (e) => {
			e.stopPropagation();
			const act = $(e.currentTarget).attr("data-act");
			const name = $(e.currentTarget).closest(".pb-row").attr("data-name");
			if (act === "toggle") this.toggle(name);
			else if (act === "add") this.task_dialog({ parent_task: name });
			else if (act === "new") this.task_dialog({});
			else if (act === "chat") this.open(name, "chat");
			else if (act === "why") this.show_warnings(name);
			else if (act === "people") this.involvement_dialog(name);
			else if (act === "info") this.toggle_open(name);
			else if (act === "expand-all") this.set_all_collapsed(false);
			else if (act === "collapse-all") this.set_all_collapsed(true);
		});
		this.$grid.on("click", ".pb-row[data-name] .pb-tree", (e) => {
			if ($(e.target).closest("a[href]").length) return;
			const name = $(e.currentTarget).closest(".pb-row").attr("data-name");
			if (e.shiftKey) {
				e.preventDefault();
				this.select(name, true);
			} else {
				this.select(name, false);
				this.scroll_to_task(name);
			}
		});
		this.$grid.on("click", ".pb-grp .pb-tree", (e) => {
			this.toggle($(e.currentTarget).closest(".pb-row").attr("data-grp"));
		});
		this.$grid.on("mouseenter", ".pb-row[data-name]", (e) => {
			if (!document.body.classList.contains("pb-panning")) {
				this.highlight($(e.currentTarget).attr("data-name"));
			}
		});
		this.$grid.on("mouseleave", () => this.highlight(null));
		this.$grid.on("mousedown", ".pb-bar", (e) => {
			if (this.edit) this.start_drag(e, $(e.currentTarget));
		});
		// Read-only: a bar, its name tab or its name opens the task card.
		this.$grid.on("click", ".pb-bar[data-name], .pb-bar-tag[data-name]", (e) => {
			if (this.edit || document.body.classList.contains("pb-panning")) return;
			e.stopPropagation();
			this.toggle_open($(e.currentTarget).attr("data-name"));
		});
		this.$scroll.on("mousedown", (e) => this.start_pan(e));
		this.$grid.on("dblclick", ".pb-row[data-name] .pb-time", (e) => {
			if (!this.edit || $(e.target).closest(".pb-bar").length) return;
			const name = $(e.currentTarget).closest(".pb-row").attr("data-name");
			const t = this.nodes[name];
			if (t.span_s !== null || (this.kids[name] || []).length) return;
			const offset = e.pageX - $(e.currentTarget).offset().left;
			const day = this.origin + Math.floor(offset / this.ppd) * PB_DAY;
			this.stage(name, day, day);
			this.restage();
		});
	}

	// Drag the empty timeline to scroll it, like a map.
	start_pan(e) {
		if (e.button !== 0 || this.dragging) return;
		if (!$(e.target).closest(".pb-time").length || $(e.target).closest(".pb-bar, .pb-pause").length)
			return;
		e.preventDefault();
		const x0 = e.pageX;
		const y0 = e.pageY;
		const left0 = this.$scroll.scrollLeft();
		const top0 = $(window).scrollTop();
		let moved = false;
		$(document)
			.on("mousemove.pbpan", (ev) => {
				const dx = ev.pageX - x0;
				const dy = ev.pageY - y0;
				if (!moved && Math.abs(dx) + Math.abs(dy) < 4) return;
				if (!moved) {
					moved = true;
					$("body").addClass("pb-panning");
				}
				this.$scroll.scrollLeft(left0 - dx);
				$(window).scrollTop(top0 - dy);
			})
			.on("mouseup.pbpan", () => {
				$(document).off("mousemove.pbpan mouseup.pbpan");
				$("body").removeClass("pb-panning");
			});
	}

	toggle(name) {
		if (this.collapsed.has(name)) this.collapsed.delete(name);
		else this.collapsed.add(name);
		this.store(`pb-collapsed:${this.project}`, JSON.stringify([...this.collapsed]));
		this.render();
	}

	set_all_collapsed(state) {
		this.collapsed = new Set(state ? Object.keys(this.kids) : []);
		this.store(`pb-collapsed:${this.project}`, JSON.stringify([...this.collapsed]));
		this.render();
	}

	select(name, shift) {
		if (shift && this.sel.a && this.sel.a !== name) {
			this.sel.b = name;
			this.range = this.path(this.sel.a, name);
			if (!this.range) {
				frappe.show_alert({
					message: __(
						"These tasks are not connected: pick a subtask of the first task or a task that depends on it"
					),
					indicator: "orange",
				});
			}
		} else {
			this.sel = { a: name, b: null };
			this.range = null;
		}
		this.render_selection();
		this.render_footer();
	}

	path(a, b) {
		const up = (from, to) => {
			const chain = [from];
			let cur = this.nodes[from].parent_task;
			while (cur && this.nodes[cur]) {
				if (cur === to) return [to, ...chain.reverse()];
				chain.push(cur);
				cur = this.nodes[cur].parent_task;
			}
			return null;
		};
		const bfs = (from, to) => {
			const next = {};
			this.data.dependencies.forEach((d) => (next[d.source] ||= []).push(d.target));
			const prev = { [from]: null };
			const queue = [from];
			while (queue.length) {
				const n = queue.shift();
				if (n === to) {
					const out = [];
					for (let c = to; c !== null; c = prev[c]) out.unshift(c);
					return out;
				}
				(next[n] || []).forEach((m) => {
					if (!(m in prev)) {
						prev[m] = n;
						queue.push(m);
					}
				});
			}
			return null;
		};
		return up(b, a) || up(a, b) || bfs(a, b) || bfs(b, a);
	}

	start_drag(e, $bar) {
		if (e.button !== 0) return;
		e.preventDefault();
		const name = $bar.attr("data-name");
		const t = this.nodes[name];
		const group = (this.kids[name] || []).length > 0;
		const offset = e.pageX - $bar.offset().left;
		const width = $bar.outerWidth();
		let mode = "move";
		if (!group && offset < 7) mode = "start";
		else if (!group && offset > width - 7) mode = "end";
		const names = group ? this.subtree(name) : [name];
		const $bars = this.$grid
			.find(".pb-bar")
			.filter((_, el) => names.includes(el.getAttribute("data-name")));
		const orig = $bars.toArray().map((el) => ({ el, left: el.offsetLeft, width: el.offsetWidth }));
		const x0 = e.pageX;
		let dd = 0;
		this.dragging = true;
		const $tip = $(`<div class="pb-drag-tip"></div>`).appendTo($bar.parent());
		const fmt = (ms) => frappe.datetime.str_to_user(pb_iso(ms));
		const show_tip = () => {
			let s = t.plan_s;
			let en = t.plan_e;
			if (mode === "move") {
				s += dd * PB_DAY;
				en += dd * PB_DAY;
			} else if (mode === "start") s = Math.min(s + dd * PB_DAY, en);
			else en = Math.max(en + dd * PB_DAY, s);
			const shift = dd ? ` (${dd > 0 ? "+" : ""}${dd} ${__("d")})` : "";
			$tip.text(`${fmt(s)} → ${fmt(en)}${shift}`).css("left", $bar.position().left);
		};
		show_tip();
		$("body").addClass("pb-dragging");
		const ppd = this.ppd;

		const move = (ev) => {
			dd = Math.round((ev.pageX - x0) / ppd);
			orig.forEach((o) => {
				if (mode === "move") o.el.style.left = `${o.left + dd * ppd}px`;
				else if (mode === "start") {
					const d = Math.min(dd, Math.round(o.width / ppd) - 1);
					o.el.style.left = `${o.left + d * ppd}px`;
					o.el.style.width = `${o.width - d * ppd}px`;
				} else o.el.style.width = `${Math.max(o.width + dd * ppd, ppd)}px`;
			});
			show_tip();
		};
		const up = () => {
			$(document).off("mousemove.pbdrag mouseup.pbdrag");
			$("body").removeClass("pb-dragging");
			this.dragging = false;
			$tip.remove();
			if (!dd) {
				this.select(name, false);
				return;
			}
			if (group) {
				// Shift every dated task of the branch, as the server did on a group drag.
				names.forEach((n) => {
					const c = this.nodes[n];
					const p = this.pending[n];
					const cs = p ? p.s : c.exp_start_date ? pb_utc(c.exp_start_date) : null;
					const ce = p ? p.e : c.exp_end_date ? pb_utc(c.exp_end_date) : cs;
					if (cs === null) return;
					this.stage(n, cs + dd * PB_DAY, ce + dd * PB_DAY);
				});
			} else {
				let s = t.plan_s;
				let en = t.plan_e;
				if (mode === "move") {
					s += dd * PB_DAY;
					en += dd * PB_DAY;
				} else if (mode === "start") s = Math.min(s + dd * PB_DAY, en);
				else en = Math.max(en + dd * PB_DAY, s);
				this.stage(name, s, en);
			}
			this.restage();
		};
		$(document).on("mousemove.pbdrag", move).on("mouseup.pbdrag", up);
	}

	// --- dialogs -------------------------------------------------------------------

	// A task, a subtask of a picked parent, or a task that starts after a picked one. Opened from
	// a row's "+" the parent is fixed and a top-level task is not offered.
	task_dialog(defaults) {
		if (!this.project) return;
		const locked = defaults.parent_task && this.nodes[defaults.parent_task];
		const project_of = () =>
			this.multi ? (locked && locked.project) || (d && d.get_value("project")) || null : this.project;
		const kinds = [
			...(locked ? [] : [{ value: "task", label: __("Task") }]),
			{ value: "subtask", label: __("Subtask") },
			{ value: "after", label: __("Starts after another task") },
		];
		let apply_after = () => {};
		const d = new frappe.ui.Dialog({
			title: locked ? __("New subtask of {0}", [locked.subject]) : __("New Task"),
			fields: [
				...(this.multi
					? [
							{
								fieldname: "project",
								label: __("Project"),
								fieldtype: "Link",
								options: "Project",
								reqd: 1,
								default: (locked && locked.project) || this.projects[0],
								read_only: locked ? 1 : 0,
								get_query: () => ({ filters: { name: ["in", this.projects] } }),
								change: () => {
									const p = this.data.projects.find(
										(x) => x.name === d.get_value("project")
									);
									if (p) d.set_value("custom_is_billable", cint(p.custom_is_billable));
								},
							},
					  ]
					: []),
				{
					fieldname: "kind",
					label: __("Type"),
					fieldtype: "Select",
					options: kinds,
					default: locked ? "subtask" : "task",
					reqd: 1,
					change: () => apply_after(),
				},
				{
					fieldname: "parent_task",
					label: __("Parent Task"),
					fieldtype: "Link",
					options: "Task",
					default: defaults.parent_task,
					read_only: locked ? 1 : 0,
					depends_on: locked ? "" : "eval:doc.kind=='subtask'",
					mandatory_depends_on: locked ? "" : "eval:doc.kind=='subtask'",
					get_query: () => ({ filters: { project: project_of() } }),
				},
				{
					fieldname: "after_task",
					label: __("Starts After"),
					fieldtype: "Link",
					options: "Task",
					depends_on: "eval:doc.kind=='after'",
					mandatory_depends_on: "eval:doc.kind=='after'",
					description: __("The new task can start only when this task is completed"),
					get_query: () => ({
						filters: locked
							? { project: project_of(), parent_task: locked.name }
							: { project: project_of() },
					}),
					change: () => apply_after(),
				},
				{ fieldtype: "Section Break" },
				{ fieldname: "subject", label: __("Subject"), fieldtype: "Data", reqd: 1 },
				{ fieldtype: "Column Break" },
				{
					fieldname: "exp_start_date",
					label: __("Expected Start Date"),
					fieldtype: "Date",
					default: frappe.datetime.get_today(),
					change: () => apply_after(),
				},
				{ fieldname: "exp_end_date", label: __("Expected End Date"), fieldtype: "Date" },
				{ fieldtype: "Section Break" },
				this.assignee_field(),
				{ fieldname: "description", label: __("Description"), fieldtype: "Small Text" },
				{
					fieldname: "custom_is_billable",
					label: __("Billable"),
					fieldtype: "Check",
					default: cint(this.data?.project?.custom_is_billable),
					description: __("Salary of the time people log on the task counts as its cost"),
				},
			],
			primary_action_label: __("Create"),
			primary_action: async (values) => {
				const after = values.kind === "after" ? values.after_task : null;
				const earliest = after ? this.earliest_after(after) : null;
				if (earliest && values.exp_start_date && values.exp_start_date < earliest.date) {
					frappe.msgprint(earliest.text);
					return;
				}
				// A task that waits for another one sits next to it in the tree.
				const parent_task =
					values.kind === "subtask"
						? values.parent_task
						: after
						? locked
							? locked.name
							: this.nodes[after]?.parent_task || null
						: null;
				d.disable_primary_action();
				try {
					const name = await frappe.xcall(`${PB_API}.create_task`, {
						project: values.project || this.project,
						subject: values.subject,
						parent_task,
						exp_start_date: values.exp_start_date,
						exp_end_date: values.exp_end_date || values.exp_start_date,
						assignees: values.assignees || [],
						description: values.description,
						after_task: after,
						billable: values.custom_is_billable ? 1 : 0,
					});
					d.hide();
					if (parent_task) {
						this.collapsed.delete(parent_task);
						this.store(`pb-collapsed:${this.project}`, JSON.stringify([...this.collapsed]));
					}
					await this.load();
					this.select(name, false);
					this.open(name);
				} finally {
					d.enable_primary_action();
				}
			},
		});
		// "Starts after": the start may not be earlier than the picked task allows.
		let busy = false;
		apply_after = () => {
			if (busy || !d.fields_dict) return;
			const after = d.get_value("kind") === "after" ? d.get_value("after_task") : null;
			const earliest = after ? this.earliest_after(after) : null;
			d.set_df_property(
				"after_task",
				"description",
				earliest ? earliest.text : __("The new task can start only when this task is completed")
			);
			if (!earliest) return;
			const start = d.get_value("exp_start_date");
			if (start && start >= earliest.date) return;
			busy = true;
			const end = d.get_value("exp_end_date");
			const length = start && end ? frappe.datetime.get_diff(end, start) : 0;
			d.set_value("exp_start_date", earliest.date)
				.then(() =>
					end || length
						? d.set_value(
								"exp_end_date",
								frappe.datetime.add_days(earliest.date, Math.max(length, 0))
						  )
						: null
				)
				.finally(() => (busy = false));
		};
		this.name_pills(d.fields_dict);
		d.show();
	}

	// The earliest start for a task waiting for `name`: the day after its expected end while it
	// is open, the day it was completed once it is done.
	earliest_after(name) {
		const prev = this.nodes[name];
		if (!prev) return null;
		const user = (v) => frappe.datetime.str_to_user(v);
		if (prev.status === "Completed" && prev.completed_on) {
			const date = String(prev.completed_on).slice(0, 10);
			return {
				date,
				text: __("Task {0} was completed on {1}: the start cannot be earlier", [
					pb_esc(prev.subject),
					user(date),
				]),
			};
		}
		if (prev.status === "Cancelled" || !prev.exp_end_date) return null;
		const end = String(prev.exp_end_date).slice(0, 10);
		const date = frappe.datetime.add_days(end, 1);
		return {
			date,
			text: __("Task {0} is planned to end on {1}: the start cannot be earlier than {2}", [
				pb_esc(prev.subject),
				user(end),
				user(date),
			]),
		};
	}

	pause_dialog(name) {
		const t = this.nodes[name];
		const open_kids = this.subtree(name).filter(
			(n) => n !== name && !this.is_done(this.nodes[n]) && !this.nodes[n].custom_is_paused
		).length;
		const d = new frappe.ui.Dialog({
			title: __("Pause: {0}", [t.subject]),
			fields: [
				{
					fieldname: "reason_type",
					label: __("Reason"),
					fieldtype: "Link",
					options: "Task Pause Reason",
					get_query: () => ({ filters: { is_active: 1 } }),
				},
				{
					fieldname: "comment",
					label: __("Comment"),
					fieldtype: "Small Text",
					reqd: 1,
					description: __("Why is the task paused? Posted to the task chat."),
				},
				...(open_kids
					? [
							{
								fieldtype: "HTML",
								options: `<div class="text-muted small">${__(
									"{0} subtasks will be paused too",
									[open_kids]
								)}</div>`,
							},
					  ]
					: []),
			],
			primary_action_label: __("Pause"),
			primary_action: async (values) => {
				await frappe.xcall(`${PB_API}.pause_task`, {
					task: name,
					reason_type: values.reason_type,
					comment: values.comment,
				});
				d.hide();
				this.load();
			},
		});
		d.show();
	}

	async resume(name) {
		await frappe.xcall(`${PB_API}.resume_task`, { task: name });
		frappe.show_alert({ message: __("Task resumed"), indicator: "green" });
		this.load();
	}

	async ledger_dialog(names, title) {
		const d = new frappe.ui.Dialog({
			title: __("Spending: {0}", [title]),
			size: "extra-large",
			fields: [{ fieldname: "table", fieldtype: "HTML" }],
		});
		d.show();
		const $wrap = d.fields_dict.table.$wrapper.html(`<div class="text-muted">${__("Loading")}...</div>`);
		const rows = await frappe.xcall(`${PB_API}.get_ledger`, { tasks: names });
		this.ledger_table($wrap, rows, names.length > 1);
	}

	// Spending in blocks, as an estimate is laid out: materials, pay of people (a list per
	// person), incoming invoices and payments, and extra costs that are not booked anywhere.
	ledger_table($wrap, rows, with_task, on_remove) {
		const cur = this.data.currency;
		const sum = (list) => list.reduce((s, r) => s + flt(r.amount), 0);
		// Estimates made while a task was New come marked `expected`: shown beside the actual
		// spending, never added to it.
		const planned = rows.filter((r) => r.expected);
		rows = rows.filter((r) => !r.expected);
		if (!rows.length && !planned.length) {
			$wrap.html(`<div class="text-muted">${__("Nothing spent yet")}</div>`);
			return;
		}
		const kind_of = (r) => {
			if (r.doctype === "Stock Entry" || (r.doctype === "Task Expense" && r.item_code))
				return "materials";
			if (r.doctype === "Task Work Log" || r.doctype === "Timesheet") return "people";
			if (r.doctype === "Task Expense") return "extra";
			return "invoices";
		};
		const groups = [
			["materials", __("Consumable materials")],
			["people", __("Employee pay")],
			["invoices", __("Purchase invoices and payments")],
			["extra", __("Additional expenses (not booked)")],
		];
		const date_col = (footer) => ({
			key: "date",
			label: __("Date"),
			pin: true,
			nowrap: true,
			html: (r) => pb_esc(r.date ? frappe.datetime.str_to_user(r.date) : ""),
			footer,
		});
		const doc_col = {
			key: "name",
			label: __("Document"),
			nowrap: true,
			html: (r) => {
				if (r.doctype === "Task Work Log")
					return `<span class="text-muted">${__("Work time")}</span>`;
				if (r.doctype === "Task Expense") {
					const item = r.item_code
						? `<a href="${pb_esc(frappe.utils.get_form_link("Item", r.item_code))}">${pb_esc(
								r.item_code
						  )}</a>`
						: `<span class="text-muted">—</span>`;
					const remove = on_remove
						? ` <button class="btn btn-xs btn-link pb-exp-remove" data-row="${pb_esc(r.name)}"
							data-task="${pb_esc(r.task)}" title="${__("Remove")}"><i class="fa fa-trash-o"></i></button>`
						: "";
					return item + remove;
				}
				return r.name
					? `<a href="${pb_esc(frappe.utils.get_form_link(r.doctype, r.name))}">${pb_esc(
							r.name
					  )}</a>`
					: `<span class="text-muted">${__("No access")}</span>`;
			},
		};
		const task_col = {
			key: "task",
			label: __("Task"),
			html: (r) => pb_esc((this.nodes[r.task] && this.nodes[r.task].subject) || r.task),
		};
		const money_col = (list) => ({
			key: "amount",
			label: __("Amount"),
			align: "right",
			nowrap: true,
			value: (r) => flt(r.amount),
			html: (r) => format_currency(r.amount, cur),
			footer: format_currency(sum(list), cur),
		});
		const table = (list, key, columns) => {
			const $t = $(`<div class="pb-dt"></div>`).appendTo($wrap);
			new erpnext.DataTable({
				parent: $t,
				storage_key: `project-board-ledger-${key}`,
				max_height: "40vh",
				rows: list,
				columns,
			});
		};
		const both = (actual, plan) =>
			plan.length
				? `<span class="pb-led-exp">${__("Expected", null, "Spending amount")} ${format_currency(
						sum(plan),
						cur
				  )}</span>
					${__("Actual", null, "Spending amount")} <b>${format_currency(sum(actual), cur)}</b>`
				: `<b>${format_currency(sum(actual), cur)}</b>`;
		const head = (text, list, plan, cls) =>
			$(`<div class="pb-led-head ${cls || ""}"><span>${pb_esc(text)}</span>
				<span>${both(list, plan)}</span></div>`).appendTo($wrap);

		$wrap.empty();
		groups.forEach(([key, label]) => {
			const list = rows.filter((r) => kind_of(r) === key);
			const plan = planned.filter((r) => kind_of(r) === key);
			if (!list.length && !plan.length) return;
			head(label, list, plan);
			if (key === "people") {
				const people = {};
				[...list, ...plan].forEach((r) => {
					const who = r.user || r.title || "—";
					const p = (people[who] ||= { user: r.user, name: r.title, rows: [], plan: [] });
					(r.expected ? p.plan : p.rows).push(r);
				});
				Object.values(people)
					.sort((a, b) => sum(b.rows) - sum(a.rows) || sum(b.plan) - sum(a.plan))
					.forEach((p) => {
						const hours = p.rows.reduce((s, r) => s + flt(r.hours), 0);
						const rate = (amount, h) =>
							h ? `${format_currency(amount / h, cur)} / ${__("h")}` : "";
						$(`<div class="pb-led-person">
							${p.user ? erpnext.entity.user(p.user, { size: 20 }) : `<b>${pb_esc(p.name || "—")}</b>`}
							<span class="text-muted">${
								hours
									? pb_esc(erpnext.task_work.duration(hours)) +
									  " · " +
									  rate(sum(p.rows), hours)
									: ""
							}</span>
							<span>${both(p.rows, p.plan)}</span></div>`).appendTo($wrap);
						if (!p.rows.length) return;
						table(p.rows, `${key}-person`, [
							date_col(__("Total")),
							{ key: "doctype", label: __("Type"), html: (r) => pb_esc(__(r.doctype)) },
							{
								key: "hours",
								label: __("Time"),
								align: "right",
								value: (r) => flt(r.hours),
								html: (r) => (r.hours ? pb_esc(erpnext.task_work.duration(r.hours)) : ""),
								footer: hours ? pb_esc(erpnext.task_work.duration(hours)) : "",
							},
							{
								key: "rate",
								label: __("Rate per hour"),
								align: "right",
								value: (r) => (flt(r.hours) ? flt(r.amount) / flt(r.hours) : 0),
								html: (r) => rate(r.amount, flt(r.hours)),
								footer: rate(sum(p.rows), hours),
							},
							doc_col,
							...(with_task ? [task_col] : []),
							money_col(p.rows),
						]);
					});
				return;
			}
			const cols = (rs) => [
				date_col(__("Total")),
				{ key: "doctype", label: __("Type"), html: (r) => pb_esc(__(r.doctype)) },
				doc_col,
				{ key: "title", label: __("Details"), html: (r) => pb_esc(r.title) },
				{ key: "status", label: __("Status"), html: (r) => pb_esc(r.status ? __(r.status) : "") },
				...(with_task ? [task_col] : []),
				money_col(rs),
			];
			if (list.length) table(list, key, cols(list));
			if (plan.length) {
				$(`<div class="pb-led-person text-muted">${__("Planned")}</div>`).appendTo($wrap);
				table(plan, `${key}-planned`, cols(plan));
			}
		});
		$(`<div class="pb-led-head pb-led-total"><span>${__("Total")}</span>
			<span>${both(rows, planned)}</span></div>`).appendTo($wrap);
		if (on_remove) {
			$wrap.off("click.pbexp").on("click.pbexp", ".pb-exp-remove", (e) => {
				const $b = $(e.currentTarget);
				on_remove($b.attr("data-task"), $b.attr("data-row"));
			});
		}
	}

	// One line per person over time: solid while the task had all their time, striped when they
	// shared it with other tasks (half, a third...), red for the stretches they stopped.
	async involvement_dialog(name) {
		const t = this.nodes[name];
		const d = new frappe.ui.Dialog({
			title: __("Involvement: {0}", [t.subject]),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "chart" }],
		});
		d.show();
		await this.render_involvement(d.fields_dict.chart.$wrapper, name);
	}

	async render_involvement($c, name) {
		$c.html(`<div class="text-muted">${__("Loading")}...</div>`);
		const r = await frappe.xcall(`${PB_API}.get_involvement`, { task: name });
		const people = r.people.filter((p) => p.segments.length || p.pauses.length);
		if (!r.from || !people.length) {
			$c.html(`<div class="text-muted">${__("Nobody has logged work on this task yet")}</div>`);
			return;
		}
		let lo = pb_wall(r.from);
		let hi = Math.max(pb_wall(r.to), lo + 3600000);
		const pad = (hi - lo) * 0.02;
		lo -= pad;
		hi += pad;
		const pos = (s) => (((pb_wall(s) - lo) / (hi - lo)) * 100).toFixed(3);
		const wide = (a, b) => Math.max(((pb_wall(b) - pb_wall(a)) / (hi - lo)) * 100, 0.25).toFixed(3);
		const short = hi - lo < 2 * 86400000;
		const fmt = (s) =>
			frappe.datetime.str_to_user(String(s).slice(0, short ? 19 : 10)).replace(/:\d\d$/, "");
		const ticks = Array.from({ length: 6 }, (_v, i) => lo + ((hi - lo) * i) / 5)
			.map(
				(ms, i) =>
					`<span style="left:${(i * 20).toFixed(1)}%">${pb_esc(
						fmt(new Date(ms).toISOString().replace("T", " "))
					)}</span>`
			)
			.join("");
		const color = "var(--green-500, #2f9d58)";
		// the share of time is the shade: full colour for all their time, paler for a shared stretch
		const shade = (share) => (0.3 + 0.7 * Math.min(share, 1)).toFixed(2);
		const rows = people
			.map((p) => {
				const segs = p.segments
					.map(
						(s) =>
							`<div class="pb-inv-seg" style="left:${pos(s.from)}%;width:${wide(
								s.from,
								s.to
							)}%;background:${color};opacity:${shade(s.share)}" title="${pb_esc(
								`${fmt(s.from)} – ${fmt(s.to)}: ${
									s.tasks > 1
										? __("{0} tasks at once, {1}% of time", [
												s.tasks,
												Math.round(s.share * 100),
										  ])
										: __("100% of time")
								} · ${erpnext.task_work.duration(s.hours)}`
							)}"></div>`
					)
					.join("");
				const off = (p.off || [])
					.map(
						(x) =>
							`<div class="pb-inv-off" style="left:${pos(x.from)}%;width:${wide(
								x.from,
								x.to
							)}%" title="${pb_esc(
								`${fmt(x.from)} – ${fmt(x.to)}: ${__("Non-working time")}`
							)}"></div>`
					)
					.join("");
				const stops = p.pauses
					.map(
						(x) =>
							`<div class="pb-inv-pause" style="left:${pos(x.from)}%;width:${wide(
								x.from,
								x.to
							)}%" title="${pb_esc(
								`${fmt(x.from)} – ${x.open ? __("now") : fmt(x.to)}: ${x.reason || ""} ${
									x.comment || ""
								}`
							)}"></div>`
					)
					.join("");
				return `<div class="pb-inv-row">
					<div class="pb-inv-who">${erpnext.entity.user(
						{ user: p.user, full_name: p.full_name, user_image: p.user_image },
						{ size: 20 }
					)}<span class="text-muted small">${pb_esc(
					erpnext.task_work.duration(p.hours)
				)}</span></div>
					<div class="pb-inv-line"><div class="pb-inv-track">${off}${segs}</div><div class="pb-inv-stops">${stops}</div></div>
				</div>`;
			})
			.join("");
		$c.html(`<div class="pb-inv">
			${rows}
			<div class="pb-inv-row"><div class="pb-inv-who"></div><div class="pb-inv-axis">${ticks}</div></div>
			<div class="pb-inv-legend text-muted small">
				<span><i class="pb-inv-key" style="background:${color};opacity:${shade(1)}"></i> ${__(
			"All their time"
		)}</span>
				<span><i class="pb-inv-key" style="background:${color};opacity:${shade(0.5)}"></i> ${__(
			"Shared with another task (50%)"
		)}</span>
				<span><i class="pb-inv-key" style="background:${color};opacity:${shade(1 / 3)}"></i> ${__(
			"Shared with two tasks (33%)"
		)}</span>
				<span><i class="pb-inv-key pb-inv-key-off"></i> ${__("Non-working time")}</span>
				<span><i class="pb-inv-key pb-inv-key-stop"></i> ${__("Stopped working")}</span>
			</div></div>`);
	}

	bottlenecks() {
		if (!this.data) return;
		const scope = this.sel.a ? this.subtree(this.sel.a) : this.data.tasks.map((t) => t.name);
		const in_scope = new Set(scope);
		const title = this.sel.a ? this.nodes[this.sel.a].subject : this.data.project.project_name;
		const d = new frappe.ui.Dialog({
			title: __("Bottlenecks: {0}", [title]),
			size: "extra-large",
			fields: [
				{ fieldtype: "HTML", fieldname: "tasks" },
				{ fieldtype: "HTML", fieldname: "reasons" },
				{ fieldtype: "HTML", fieldname: "open" },
			],
		});
		d.show();
		const heading = (text) => `<h5 class="pb-h5">${pb_esc(text)}</h5><div class="pb-dt"></div>`;
		const open_task = (name) => {
			d.hide();
			this.select(name, false);
			this.open(name, "pauses");
		};

		const leaves = scope
			.map((n) => this.nodes[n])
			.filter((t) => !(this.kids[t.name] || []).length && t.pause_hours > 0)
			.sort((a, b) => b.pause_hours - a.pause_hours);
		const $t = d.fields_dict.tasks.$wrapper.html(heading(__("Tasks by pause time")));
		if (leaves.length) {
			new erpnext.DataTable({
				parent: $t.find(".pb-dt"),
				storage_key: "project-board-bottleneck-tasks",
				max_height: "260px",
				rows: leaves,
				on_row_click: (r) => open_task(r.name),
				columns: [
					{ key: "subject", label: __("Task"), pin: true, html: (r) => pb_esc(r.subject) },
					{ key: "status", label: __("Status"), html: (r) => pb_esc(__(r.status)) },
					{
						key: "pause_hours",
						label: __("Pause"),
						align: "right",
						value: (r) => r.pause_hours,
						html: (r) => pb_days(r.pause_hours),
					},
					{
						key: "work_hours",
						label: __("Work"),
						align: "right",
						value: (r) => r.work_hours,
						html: (r) => pb_days(r.work_hours),
					},
					{
						key: "share",
						label: __("Pause share"),
						align: "right",
						value: (r) => r.pause_hours / (r.pause_hours + r.work_hours || 1),
						html: (r) => {
							const share = r.pause_hours / (r.pause_hours + r.work_hours || 1);
							return `<b style="color:${this.share_color(share)}">${Math.round(
								share * 100
							)}%</b>`;
						},
					},
				],
			});
		} else {
			$t.find(".pb-dt").html(`<div class="text-muted">${__("No pauses")}</div>`);
		}

		const rows = this.data.pauses.filter((p) => in_scope.has(p.parent));
		const by_reason = {};
		rows.forEach((p) => {
			const key = p.reason_type || __("No reason");
			const r = (by_reason[key] ||= { reason: key, hours: 0, count: 0, tasks: {} });
			r.hours += flt(p.hours);
			r.count += 1;
			r.tasks[p.parent] = (r.tasks[p.parent] || 0) + flt(p.hours);
		});
		const reasons = Object.values(by_reason).sort((a, b) => b.hours - a.hours);
		const max = reasons.length ? reasons[0].hours || 1 : 1;
		const $r = d.fields_dict.reasons.$wrapper.html(heading(__("Pause time by reason")));
		if (reasons.length) {
			new erpnext.DataTable({
				parent: $r.find(".pb-dt"),
				storage_key: "project-board-bottleneck-reasons",
				max_height: "220px",
				rows: reasons,
				columns: [
					{ key: "reason", label: __("Reason"), pin: true, html: (r) => pb_esc(r.reason) },
					{
						key: "hours",
						label: __("Pause"),
						value: (r) => r.hours,
						html: (r) => `<span class="pb-meter"><span style="width:${
							(r.hours / max) * 100
						}%"></span></span>
							${pb_days(r.hours)}`,
					},
					{
						key: "count",
						label: __("Pauses"),
						align: "right",
						value: (r) => r.count,
						html: (r) => r.count,
					},
					{
						key: "tasks",
						label: __("Tasks"),
						sortable: false,
						html: (r) =>
							Object.entries(r.tasks)
								.sort((a, b) => b[1] - a[1])
								.map(
									([n, h]) =>
										`<a class="pb-task-chip" data-task="${pb_esc(n)}" title="${pb_esc(
											pb_days(h)
										)}">${pb_esc(this.nodes[n] ? this.nodes[n].subject : n)}</a>`
								)
								.join(" "),
					},
				],
			});
			$r.off("click.pbchip").on("click.pbchip", ".pb-task-chip", (e) =>
				open_task($(e.currentTarget).attr("data-task"))
			);
		} else {
			$r.find(".pb-dt").html(`<div class="text-muted">${__("No pauses")}</div>`);
		}

		const open = rows.filter((p) => !p.resumed_on).sort((a, b) => (a.paused_on < b.paused_on ? -1 : 1));
		// Tasks whose every assignee is on leave or sick are held up too, without a pause row.
		scope
			.map((n) => this.nodes[n])
			.filter((t) => (t.unavailable || []).length && !this.is_done(t))
			.forEach((t) =>
				open.push({
					parent: t.name,
					paused_on: null,
					hours: 0,
					reason_type: __("Nobody is available"),
					comment: this.away_lines(t).join("; "),
					paused_by: null,
				})
			);
		const $o = d.fields_dict.open.$wrapper.html(heading(__("Paused right now")));
		if (open.length) {
			new erpnext.DataTable({
				parent: $o.find(".pb-dt"),
				storage_key: "project-board-bottleneck-open",
				max_height: "260px",
				rows: open,
				on_row_click: (r) => open_task(r.parent),
				columns: [
					{
						key: "parent",
						label: __("Task"),
						pin: true,
						html: (r) => pb_esc(this.nodes[r.parent] ? this.nodes[r.parent].subject : r.parent),
					},
					{
						key: "paused_on",
						label: __("Since"),
						html: (r) =>
							r.paused_on
								? `${pb_esc(frappe.datetime.str_to_user(r.paused_on))} · ${pb_days(r.hours)}`
								: pb_esc(__("Today")),
					},
					{ key: "reason_type", label: __("Reason"), html: (r) => pb_esc(r.reason_type) },
					{ key: "comment", label: __("Comment"), html: (r) => pb_esc(r.comment) },
					{
						key: "paused_by",
						label: __("Paused By"),
						html: (r) => (r.paused_by ? erpnext.entity.user(r.paused_by, { size: 18 }) : ""),
					},
				],
			});
		} else {
			$o.find(".pb-dt").html(`<div class="text-muted">${__("Nothing is paused")}</div>`);
		}
	}

	// --- drawer --------------------------------------------------------------------

	async open(name, tab) {
		if (!this.nodes || !this.nodes[name]) return;
		this.current = name;
		this.mark_open();
		if (tab) this.drawer_tab = tab;
		this.$drawer.addClass("pb-drawer-open");
		if (!this.$drawer.children().length) this.make_drawer();
		await this.refresh_drawer();
	}

	make_drawer() {
		const tabs = [
			["description", "fa fa-align-left", __("Description")],
			["dod", "fa fa-check-square-o", __("Definition of Done")],
			["details", "fa fa-sliders", __("Details")],
			["spend", "fa fa-money", __("Spending")],
			["work", "fa fa-clock-o", __("Work Time")],
			["pauses", "fa fa-pause", __("Pauses")],
			["chat", "fa fa-comments", __("Chat")],
		];
		this.$drawer.html(`
			<div class="pb-dr-head">
				<div class="pb-dr-top">
					<div class="pb-dr-title"></div>
					<button class="btn btn-xs btn-primary pb-dr-save">${__("Save")}</button>
					<a class="btn btn-xs btn-default pb-dr-form" title="${__(
						"Open form"
					)}"><i class="fa fa-external-link"></i></a>
					<button class="btn btn-xs btn-default pb-dr-close" title="${__("Close")}"><i class="fa fa-times"></i></button>
				</div>
				<div class="pb-dr-work"></div>
			</div>
			<div class="pb-dr-tabs">
				${tabs
					.map(
						([key, icon, label]) =>
							`<div class="pb-dr-tab" data-tab="${key}" title="${pb_esc(
								label
							)}"><i class="${icon}"></i>
								<span class="pb-dr-lbl">${pb_esc(label)}</span><span class="pb-dr-badge"></span></div>`
					)
					.join("")}
			</div>
			<div class="pb-dr-body"></div>
			<div class="pb-dr-chat"></div>
		`);
		this.$drawer.on("click", ".pb-dr-close", () => this.close_drawer());
		this.$drawer.on("click", ".pb-dr-save", () => this.save_form());
		// Pickers, dropdowns and dialogs opened from the drawer live outside it in the DOM.
		const keep = ".modal, .datepicker, .awesomplete, .dropdown-menu, .popover, .ql-tooltip, .pb-drawer";
		$(document).on("mousedown.pbdrawer", (e) => {
			if (!this.current || !this.$drawer.hasClass("pb-drawer-open")) return;
			if (!document.body.contains(e.target) || $("body").hasClass("modal-open")) return;
			// A task name toggles the drawer itself: it opens another task or closes this one.
			if ($(e.target).closest(`${keep}, [data-act="info"], .pb-bar, .pb-bar-tag`).length) return;
			this.close_drawer();
		});
		this.$drawer.on("click", ".pb-dr-tab", (e) => {
			this.drawer_tab = $(e.currentTarget).attr("data-tab");
			this.render_drawer();
		});
		this.$drawer.on("click", "[data-open-task]", (e) => {
			e.preventDefault();
			const name = $(e.currentTarget).attr("data-open-task");
			if (this.nodes[name]) {
				this.select(name, false);
				this.open(name);
			} else frappe.set_route("Form", "Task", name);
		});
	}

	scroll_to_task(name) {
		const t = this.nodes[name];
		if (!t || t.span_s === null) return;
		const view = this.$scroll.width() - this.LEFT;
		const from = this.x(t.span_s);
		const to = this.x(t.span_e + PB_DAY);
		const left = this.$scroll.scrollLeft();
		if (from >= left + 40 && to <= left + view - 40) return;
		const target = to - from < view - 80 ? from - (view - (to - from)) / 2 : from - 40;
		this.$scroll.stop().animate({ scrollLeft: Math.max(target, 0) }, 250);
	}

	toggle_open(name) {
		if (this.current === name && this.$drawer.hasClass("pb-drawer-open")) {
			this.close_drawer();
			return;
		}
		this.select(name, false);
		this.open(name);
	}

	mark_open() {
		const $rows = this.$grid.find(".pb-row[data-name]").removeClass("pb-open");
		if (this.current) $rows.filter(`[data-name="${CSS.escape(this.current)}"]`).addClass("pb-open");
	}

	close_drawer() {
		this.current = null;
		this.mark_open();
		this.$drawer.removeClass("pb-drawer-open");
		if (this.chat) this.chat.reset();
		this.chat_ref = null;
	}

	async refresh_drawer() {
		const name = this.current;
		const detail = await frappe.xcall(`${PB_API}.get_task`, { task: name });
		if (name !== this.current) return;
		this.detail = detail;
		this.render_drawer();
	}

	render_drawer() {
		const t = this.nodes[this.current];
		const detail = this.detail;
		if (!t || !detail || detail.name !== t.name) return;
		this.$drawer.find(".pb-dr-title").html(`
			<span class="pb-dr-stbadge pb-st-${pb_slug(t.status)}">${pb_esc(__(t.status))}</span>
			<span class="pb-dr-subject">${pb_esc(t.subject)}</span>`);
		this.$drawer
			.find(".pb-dr-save")
			.toggle(!!detail.can_write && ["description", "details"].includes(this.drawer_tab));
		this.$drawer.find(".pb-dr-form").attr("href", frappe.utils.get_form_link("Task", t.name));
		this.$drawer
			.find(".pb-dr-tab")
			.removeClass("active")
			.filter(`[data-tab="${this.drawer_tab}"]`)
			.addClass("active");
		this.$drawer
			.find('.pb-dr-tab[data-tab="chat"] .pb-dr-badge')
			.text(t.chat.unread ? (t.chat.unread > 99 ? "99+" : t.chat.unread) : "")
			.toggle(!!t.chat.unread);
		this.$drawer
			.find('.pb-dr-tab[data-tab="dod"] .pb-dr-badge')
			.text(t.custom_dod_total ? `${t.custom_dod_done}/${t.custom_dod_total}` : "")
			.toggle(!!t.custom_dod_total);

		const $work = this.$drawer.find(".pb-dr-work");
		if (detail.work && (!this.is_done(t) || detail.work.working_since)) {
			erpnext.task_work.controls($work, t.name, detail.work, (next) => {
				if (this.current !== t.name || !this.detail) return;
				this.detail.work = next;
				if (this.drawer_tab === "work") this.render_drawer();
				this.reload_soon();
			});
		} else $work.empty();

		const $body = this.$drawer.find(".pb-dr-body");
		const $chat = this.$drawer.find(".pb-dr-chat");
		const chat = this.drawer_tab === "chat";
		$body.toggle(!chat);
		$chat.toggle(chat);
		if (chat) {
			this.render_chat($chat);
			return;
		}
		if (this.chat) this.chat.disengage();
		// The edit forms live on between tabs, so a half-typed change survives a tab switch.
		$body.children().detach();
		if (!this.form || this.form.detail !== detail) this.build_form(t, detail);
		if (this.drawer_tab === "description") $body.append(this.form.$desc);
		else if (this.drawer_tab === "details") $body.append(this.form.$details);
		else if (this.drawer_tab === "dod") this.render_dod($body, t, detail);
		else if (this.drawer_tab === "spend") this.render_spend($body, t);
		else if (this.drawer_tab === "pauses") this.render_pauses($body, t, detail);
		else if (this.drawer_tab === "work") {
			$(`<div class="pb-inv-tab"><button class="btn btn-sm btn-default">
				<i class="fa fa-bar-chart"></i> ${__("Involvement chart")}</button></div>`)
				.appendTo($body)
				.find("button")
				.on("click", () => this.involvement_dialog(t.name));
			erpnext.task_work.table($(`<div></div>`).appendTo($body), detail.work || {});
		}
	}

	build_form(t, detail) {
		const held = `eval:["Awaiting Info","Blocked"].includes(doc.status) && doc.status != ${JSON.stringify(
			detail.status
		)}`;
		const $desc = $(`<div class="pb-form-desc"></div>`);
		const $details = $(`<div class="pb-form-details"></div>`);
		const fg_desc = new frappe.ui.FieldGroup({
			parent: $desc,
			fields: [{ fieldname: "description", label: "", fieldtype: "Text Editor" }],
		});
		const fg = new frappe.ui.FieldGroup({
			parent: $details,
			fields: [
				{ fieldname: "subject", label: __("Subject"), fieldtype: "Data", reqd: 1 },
				{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: PB_STATUSES },
				{
					fieldname: "custom_hold_reason",
					label: __("Reason"),
					fieldtype: "Link",
					options: "Task Pause Reason",
					depends_on: held,
				},
				{
					fieldname: "custom_hold_comment",
					label: __("Why is the task held up?"),
					fieldtype: "Small Text",
					depends_on: held,
					mandatory_depends_on: held,
					description: __(
						"Posted to the task chat. The task shows as paused until the status changes."
					),
				},
				{
					fieldname: "priority",
					label: __("Priority"),
					fieldtype: "Select",
					options: ["Low", "Medium", "High", "Urgent"],
				},
				{
					fieldname: "progress",
					label: __("% Progress"),
					fieldtype: "Percent",
					read_only: detail.dod.length ? 1 : 0,
					description: detail.dod.length ? __("Calculated from the Definition of Done") : "",
				},
				{ fieldtype: "Column Break" },
				{ fieldname: "exp_start_date", label: __("Expected Start Date"), fieldtype: "Date" },
				{ fieldname: "exp_end_date", label: __("Expected End Date"), fieldtype: "Date" },
				{
					fieldname: "custom_after_task",
					label: __("Starts After"),
					fieldtype: "Link",
					options: "Task",
					description: __("Can start only when that task is completed"),
					get_query: () => ({
						filters: { project: t.project || this.project, name: ["!=", t.name] },
					}),
				},
				{
					fieldname: "custom_is_billable",
					label: __("Billable"),
					fieldtype: "Check",
					description: __("Salary of the time people log on the task counts as its cost"),
				},
				{ fieldtype: "Section Break" },
				this.assignee_field(),
			],
		});
		fg_desc.make();
		fg.make();
		this.name_pills(fg.fields_dict);
		fg_desc.set_values({ description: detail.description });
		fg.set_values({
			subject: detail.subject,
			status: detail.status,
			priority: detail.priority,
			progress: detail.progress,
			exp_start_date: detail.exp_start_date,
			exp_end_date: detail.exp_end_date,
			custom_after_task: detail.custom_after_task,
			custom_is_billable: detail.custom_is_billable,
			assignees: detail.assignees,
		});
		if (!detail.can_write) {
			[...fg.fields_list, ...fg_desc.fields_list].forEach((field) => {
				field.df.read_only = 1;
				field.refresh();
			});
		}
		this.form = { detail, fg, fg_desc, $desc, $details };
	}

	async save_form() {
		const f = this.form;
		const t = this.nodes[this.current];
		if (!f || !t || !f.detail.can_write) return;
		const values = f.fg.get_values();
		const text = f.fg_desc.get_values();
		if (!values || !text) {
			if (!values) {
				this.drawer_tab = "details";
				this.render_drawer();
			}
			return;
		}
		const detail = f.detail;
		await frappe.xcall(`${PB_API}.update_task`, {
			task: t.name,
			values: {
				subject: values.subject,
				status: values.status,
				custom_hold_reason: values.custom_hold_reason || null,
				custom_hold_comment: values.custom_hold_comment || null,
				priority: values.priority,
				...(detail.dod.length ? {} : { progress: Math.min(Math.max(flt(values.progress), 0), 100) }),
				exp_start_date: values.exp_start_date || null,
				exp_end_date: values.exp_end_date || null,
				custom_after_task: values.custom_after_task || null,
				custom_is_billable: values.custom_is_billable ? 1 : 0,
				description: text.description,
			},
			assignees: values.assignees || [],
		});
		frappe.show_alert({ message: __("Saved"), indicator: "green" });
		this.load();
	}

	render_dod($body, t, detail) {
		const users = this.data.users;
		const rows = detail.dod
			.map((r) => {
				const linked = r.task
					? `<a href="#" class="pb-dod-task" data-open-task="${pb_esc(r.task)}">
						<span class="pb-dot pb-st-${pb_slug(r.task_status)}"></span>${pb_esc(__(r.task_status || ""))}</a>`
					: "";
				const who = r.done_by
					? `<span class="text-muted small" title="${pb_esc(
							r.done_on
					  )}">${erpnext.entity.avatar_html(
							{
								name: users[r.done_by]?.full_name || r.done_by,
								key: r.done_by,
								image: users[r.done_by]?.user_image,
							},
							16
					  )} ${pb_esc(frappe.datetime.prettyDate(r.done_on))}</span>`
					: "";
				const locked = r.kind === "Task" || !detail.can_write;
				return `
					<div class="pb-dod-row${r.done ? " pb-dod-done" : ""}" data-row="${pb_esc(r.name)}">
						<input type="checkbox" class="pb-dod-check" ${r.done ? "checked" : ""} ${locked ? "disabled" : ""}
							title="${r.kind === "Task" ? __("Done when the subtask is completed") : ""}">
						<i class="fa fa-${r.kind === "Task" ? "sitemap" : "check"} pb-dod-kind"
							title="${r.kind === "Task" ? __("Subtask") : __("Checklist item")}"></i>
						<span class="pb-dod-text">${pb_esc(r.description)}</span>
						${linked}${who}
						${
							detail.can_write
								? `<button class="btn btn-xs btn-link pb-dod-remove" title="${__("Remove")}">
							<i class="fa fa-trash-o"></i></button>`
								: ""
						}
					</div>`;
			})
			.join("");
		$body.html(`
			<div class="pb-dod-help text-muted small">${__(
				"The task is completed automatically when every item is done. A subtask item creates a child task, an existing subtask item waits for that subtask."
			)}</div>
			<div class="pb-dod-list">${rows || `<div class="text-muted">${__("No items yet")}</div>`}</div>
			${
				detail.can_write
					? `<form class="pb-dod-add">
						<select class="form-control input-sm pb-dod-new-kind">
							<option value="Check">${__("Checklist item")}</option>
							<option value="Task">${__("Subtask")}</option>
							${
								(this.kids[t.name] || []).some((k) => !detail.dod.some((r) => r.task === k))
									? `<option value="Existing">${__("Existing subtask")}</option>`
									: ""
							}
						</select>
						<input class="form-control input-sm pb-dod-new-text" placeholder="${__("What must be done")}">
						<div class="pb-dod-new-task"></div>
						<button class="btn btn-sm btn-primary" type="submit">${__("Add")}</button>
					</form>`
					: ""
			}`);
		const after = (res) => {
			this.detail = res;
			this.load();
		};
		$body.find(".pb-dod-check").on("change", async (e) => {
			const row = $(e.currentTarget).closest(".pb-dod-row").attr("data-row");
			try {
				after(
					await frappe.xcall(`${PB_API}.set_dod_done`, {
						task: t.name,
						row,
						done: e.currentTarget.checked ? 1 : 0,
					})
				);
			} catch (err) {
				e.currentTarget.checked = !e.currentTarget.checked;
			}
		});
		$body.find(".pb-dod-remove").on("click", (e) => {
			const row = $(e.currentTarget).closest(".pb-dod-row").attr("data-row");
			const item = detail.dod.find((r) => r.name === row);
			const remove = async (delete_task) =>
				after(await frappe.xcall(`${PB_API}.remove_dod_item`, { task: t.name, row, delete_task }));
			if (!item.task) return remove(0);
			const d = new frappe.ui.Dialog({
				title: __("Remove item"),
				fields: [
					{
						fieldtype: "HTML",
						options: `<p>${__(
							"This item is linked to subtask {0}. Keep the subtask or delete it too?",
							[`<b>${pb_esc(item.description)}</b>`]
						)}</p>`,
					},
				],
				primary_action_label: __("Keep subtask"),
				primary_action: () => {
					d.hide();
					remove(0);
				},
				secondary_action_label: __("Delete subtask too"),
				secondary_action: () => {
					d.hide();
					remove(1);
				},
			});
			d.show();
		});
		const $pick = $body.find(".pb-dod-new-task");
		let picker = null;
		if ($pick.length) {
			const taken = new Set([t.name, ...detail.dod.map((r) => r.task).filter(Boolean)]);
			picker = frappe.ui.form.make_control({
				parent: $pick,
				df: {
					fieldtype: "Link",
					options: "Task",
					fieldname: "dod_task",
					placeholder: __("Pick a task"),
					get_query: () => ({
						filters: { parent_task: t.name, name: ["not in", [...taken]] },
					}),
				},
				only_input: true,
				render_input: true,
			});
			$pick.hide();
		}
		$body.find(".pb-dod-new-kind").on("change", (e) => {
			const existing = e.currentTarget.value === "Existing";
			$body.find(".pb-dod-new-text").toggle(!existing);
			$pick.toggle(existing);
		});
		$body.find(".pb-dod-add").on("submit", async (e) => {
			e.preventDefault();
			const kind = $body.find(".pb-dod-new-kind").val();
			if (kind === "Existing") {
				const linked_task = picker && picker.get_value();
				if (!linked_task) return;
				after(
					await frappe.xcall(`${PB_API}.add_dod_item`, { task: t.name, kind: "Task", linked_task })
				);
				return;
			}
			const description = $body.find(".pb-dod-new-text").val().trim();
			if (!description) return;
			after(await frappe.xcall(`${PB_API}.add_dod_item`, { task: t.name, description, kind }));
		});
	}

	async render_spend($body, t) {
		const kids = (this.kids[t.name] || []).length;
		const branch = kids && this.spend_branch !== false;
		const locked = this.locked;
		$body.html(`
			${
				locked
					? `<div class="pb-alert"><i class="fa fa-lock"></i>
						${pb_esc(
							__(
								"Only the expenses you logged yourself are shown. Open sensitive information with your PIN to see everything."
							)
						)}
						${this.data.can_unlock ? `<a class="pb-unlock-link">${__("Show sensitive information")}</a>` : ""}</div>`
					: `<div class="pb-dr-facts">
				<span>${__("Task only")}: <b>${format_currency(t.spent, this.data.currency, 0)}</b></span>
				${
					kids
						? `<span>${__("Incl. subtasks")}: <b>${format_currency(
								t.branch_spent,
								this.data.currency,
								0
						  )}</b></span>`
						: ""
				}
			</div>`
			}
			${
				kids
					? `<label class="pb-toggle"><input type="checkbox" class="pb-spend-branch" ${
							branch ? "checked" : ""
					  }>
						${__("Include subtasks")}</label>`
					: ""
			}
			<div class="pb-dr-actions pb-spend-add"></div>
			<div class="pb-ledger"><div class="text-muted">${__("Loading")}...</div></div>`);
		const can_write = this.detail && this.detail.name === t.name && this.detail.can_write;
		if (can_write) {
			const $add = $body.find(".pb-spend-add");
			[
				["consumable", "fa fa-cube", __("Consumables")],
				["invoice", "fa fa-file-text-o", __("Purchase Invoice")],
				["other", "fa fa-money", __("Other expense")],
			].forEach(([kind, icon, label]) =>
				$(`<button class="btn btn-default btn-sm"><i class="${icon}"></i> ${pb_esc(label)}</button>`)
					.appendTo($add)
					.on("click", () => this.expense_dialog(t, kind))
			);
		}
		$body.find(".pb-unlock-link").on("click", () => this.toggle_sensitive());
		$body.find(".pb-spend-branch").on("change", (e) => {
			this.spend_branch = e.currentTarget.checked;
			this.render_spend($body, t);
		});
		const names = branch ? this.subtree(t.name) : [t.name];
		const rows = await frappe.xcall(`${PB_API}.get_ledger`, { tasks: names });
		if (this.current !== t.name || this.drawer_tab !== "spend") return;
		const remove = can_write
			? (task, row) =>
					frappe.confirm(__("Remove this expense?"), async () => {
						await frappe.xcall(`${PB_API}.remove_expense`, { task, row });
						this.after_expense(t);
					})
			: null;
		this.ledger_table($body.find(".pb-ledger"), rows, branch, remove);
	}

	async after_expense(t) {
		frappe.show_alert({ message: __("Saved"), indicator: "green" });
		await this.load();
		if (this.current === t.name && this.drawer_tab === "spend") this.render_drawer();
	}

	expense_dialog(t, kind) {
		const cur = this.data.currency;
		const total = (d) => d.set_value("amount", flt(d.get_value("qty")) * flt(d.get_value("rate")));
		if (kind === "invoice") {
			const d = new frappe.ui.Dialog({
				title: __("Purchase Invoice for {0}", [t.subject]),
				fields: [
					{
						fieldname: "invoice",
						label: __("Purchase Invoice"),
						fieldtype: "Link",
						options: "Purchase Invoice",
						reqd: 1,
						description: __("An invoice not yet written off to another task"),
						get_query: () => ({
							filters: { docstatus: ["!=", 2], custom_task: ["is", "not set"] },
						}),
					},
				],
				primary_action_label: __("Link invoice"),
				primary_action: async (v) => {
					await frappe.xcall(`${PB_API}.link_invoice`, { task: t.name, invoice: v.invoice });
					d.hide();
					this.after_expense(t);
				},
				secondary_action_label: __("New Purchase Invoice"),
				secondary_action: () => {
					d.hide();
					frappe.new_doc("Purchase Invoice", {
						custom_task: t.name,
						project: t.project || this.project,
					});
				},
			});
			d.show();
			return;
		}
		const consumable = kind === "consumable";
		const d = new frappe.ui.Dialog({
			title: consumable
				? __("Consumables for {0}", [t.subject])
				: __("Other expense for {0}", [t.subject]),
			fields: [
				consumable
					? {
							fieldname: "item_code",
							label: __("Item"),
							fieldtype: "Link",
							options: "Item",
							reqd: 1,
							get_query: () => ({ filters: { disabled: 0 } }),
							change: async () => {
								const item_code = d.get_value("item_code");
								if (!item_code) return;
								const r = await frappe.xcall(`${PB_API}.item_rate`, {
									item_code,
									task: t.name,
								});
								if (d.get_value("item_code") !== item_code) return;
								await d.set_value("rate", r.rate);
								d.set_df_property(
									"qty",
									"description",
									r.uom ? __("In {0}", [__(r.uom)]) : ""
								);
								total(d);
							},
					  }
					: { fieldname: "description", label: __("Name"), fieldtype: "Data", reqd: 1 },
				{
					fieldname: "qty",
					label: __("Quantity"),
					fieldtype: "Float",
					default: 1,
					reqd: 1,
					change: () => total(d),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "rate",
					label: __("Price"),
					fieldtype: "Currency",
					options: cur ? "currency" : undefined,
					reqd: 1,
					description: consumable
						? __(
								"The current price of the item. It is saved with the expense and does not change later."
						  )
						: "",
					change: () => total(d),
				},
				{ fieldname: "amount", label: __("Total"), fieldtype: "Currency", read_only: 1 },
				...(t.status === "New"
					? [
							{
								fieldname: "planned",
								label: __("Planned"),
								fieldtype: "Check",
								description: __(
									"An estimate for planning: shown as expected, not counted as spent"
								),
							},
					  ]
					: []),
				{ fieldname: "currency", fieldtype: "Data", hidden: 1, default: cur },
			],
			primary_action_label: __("Add"),
			primary_action: async (v) => {
				if (flt(v.qty) <= 0) {
					frappe.msgprint(__("Quantity must be greater than zero"));
					return;
				}
				d.disable_primary_action();
				try {
					await frappe.xcall(`${PB_API}.add_expense`, {
						task: t.name,
						kind: consumable ? "Consumable" : "Other",
						qty: v.qty,
						rate: v.rate,
						item_code: v.item_code,
						description: v.description,
						planned: v.planned ? 1 : 0,
					});
					d.hide();
					this.after_expense(t);
				} finally {
					d.enable_primary_action();
				}
			},
		});
		d.show();
	}

	render_pauses($body, t, detail) {
		const rows = (this.pauses_by[t.name] || []).slice().reverse();
		const paused = t.custom_is_paused;
		$body.html(`
			<div class="pb-dr-facts">
				<span>${__("Work")}: <b>${pb_days(t.work_hours)}</b></span>
				<span>${__("Pause")}: <b>${pb_days(t.pause_hours)}</b></span>
				<span>${paused ? `<b class="pb-ic-paused"><i class="fa fa-pause-circle"></i> ${__("Paused")}</b>` : ""}</span>
			</div>
			${
				(t.unavailable || []).length
					? `<div class="pb-alert"><i class="fa fa-user-times"></i>
						<b>${__("Nobody is available")}</b><br>${this.away_lines(t).join("<br>")}</div>`
					: ""
			}
			<div class="pb-dr-actions"></div>
			<div class="pb-pause-table"></div>`);
		if (detail.can_write && paused) {
			$(
				`<button class="btn btn-sm btn-primary"><i class="fa fa-play"></i> ${__(
					"Resume",
					null,
					"Task pause"
				)}</button>`
			)
				.appendTo($body.find(".pb-dr-actions"))
				.on("click", () => this.resume(t.name));
		}
		if (!rows.length) {
			$body.find(".pb-pause-table").html(`<div class="text-muted">${__("No pauses")}</div>`);
			return;
		}
		new erpnext.DataTable({
			parent: $body.find(".pb-pause-table"),
			storage_key: "project-board-pauses",
			max_height: "50vh",
			rows,
			columns: [
				{
					key: "paused_on",
					label: __("From"),
					pin: true,
					html: (r) => pb_esc(frappe.datetime.str_to_user(r.paused_on)),
				},
				{
					key: "resumed_on",
					label: __("To"),
					html: (r) =>
						r.resumed_on
							? pb_esc(frappe.datetime.str_to_user(r.resumed_on))
							: `<b>${__("now")}</b>`,
				},
				{
					key: "hours",
					label: __("Duration"),
					align: "right",
					value: (r) => flt(r.hours),
					html: (r) => pb_days(r.hours),
				},
				{ key: "reason_type", label: __("Reason"), html: (r) => pb_esc(r.reason_type) },
				{
					key: "comment",
					label: __("Comment"),
					html: (r) =>
						(r.kind === "Person"
							? `<div class="text-muted small">${__("Stopped working")}</div>`
							: "") +
						pb_esc(r.comment) +
						(r.source_task
							? `<div class="text-muted small">${__("Paused with {0}", [
									pb_esc(
										this.nodes[r.source_task]
											? this.nodes[r.source_task].subject
											: r.source_task
									),
							  ])}</div>`
							: ""),
				},
				{
					key: "paused_by",
					label: __("By"),
					html: (r) => erpnext.entity.user(r.paused_by, { size: 18 }),
				},
			],
		});
	}

	render_chat($chat) {
		const FS = erpnext.form_sidebar_chat;
		if (!FS || !FS.FormSidebarChat || !erpnext.chat_sources) {
			$chat.html(`<div class="text-muted">${__("Chat is not available")}</div>`);
			return;
		}
		if (!this.chat) {
			FS.inject_styles();
			this.chat_frm = { doctype: "Task", docname: this.current };
			this.chat = new FS.FormSidebarChat(this.chat_frm, $chat);
		}
		if (this.chat_ref !== this.current) {
			this.chat_ref = this.current;
			this.chat_frm.docname = this.current;
			this.chat.reset();
		}
		this.chat.open();
	}
}
