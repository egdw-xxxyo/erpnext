// Табель відпусток: офіційні відпустки для кадрів, окремо від табеля обліку робочого часу.

const VACATION_SCHEDULE = "erpnext.payroll_ua.vacation_schedule";

frappe.pages["vacation-schedule"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Vacation Schedule"),
		single_column: true,
	});
	const now = new Date();
	const state = { view: "year", data: null, drag: null };
	const esc = frappe.utils.escape_html;
	const MONTHS = [
		__("January"),
		__("February"),
		__("March"),
		__("April"),
		__("May (month name)"),
		__("June"),
		__("July"),
		__("August"),
		__("September"),
		__("October"),
		__("November"),
		__("December"),
	];

	const company = page.add_field({
		fieldname: "company",
		fieldtype: "Link",
		options: "Company",
		label: __("Company"),
		default: frappe.defaults.get_user_default("Company"),
		change: () => load(),
	});
	const employee = page.add_field({
		fieldname: "employee",
		fieldtype: "Link",
		options: "Employee",
		label: __("Employee"),
		get_query: () => ({ filters: { company: company.get_value() } }),
		change: () => load(),
	});
	const year = page.add_field({
		fieldname: "year",
		fieldtype: "Int",
		label: __("Year"),
		default: now.getFullYear(),
		change: () => load(),
	});
	const month = page.add_field({
		fieldname: "month",
		fieldtype: "Select",
		label: __("Month"),
		options: MONTHS.map((name, index) => ({ label: name, value: String(index + 1) })),
		default: String(now.getMonth() + 1),
		change: () => load(),
	});

	const defaults = new Map([
		[company, frappe.defaults.get_user_default("Company") || ""],
		[employee, ""],
		[year, now.getFullYear()],
		[month, String(now.getMonth() + 1)],
	]);

	defaults.forEach((default_value, field) => add_reset(field, default_value));

	page.set_secondary_action(__("Refresh"), () => load(), "refresh");
	page.add_inner_button(__("Year"), () => set_view("year"));
	page.add_inner_button(__("Month"), () => set_view("month"));

	const $body = $(`<div class="vacation-schedule" style="padding: 12px 0"></div>`).appendTo(page.main);

	inject_styles();
	set_view("year");

	function add_reset(field, default_value) {
		const $reset = $(
			`<a class="vs-reset" title="${esc(__("Reset"))}"><i class="fa fa-times"></i></a>`
		).appendTo(field.$wrapper.find(".control-input-wrapper"));
		const sync = () => $reset.toggle(String(field.get_value() ?? "") !== String(default_value));

		$reset.on("click", () => field.set_value(default_value));
		field.$input.on("input change awesomplete-selectcomplete", () => setTimeout(sync));
		field.$wrapper.on("change", sync);
		sync();
		field.vs_sync_reset = sync;
	}

	function set_view(view) {
		state.view = view;
		month.$wrapper.toggle(view === "month");
		load();
	}

	function args() {
		return {
			company: company.get_value(),
			year: cint(year.get_value()) || now.getFullYear(),
			month: cint(month.get_value()) || now.getMonth() + 1,
			employee: employee.get_value() || null,
		};
	}

	function load() {
		const params = args();

		if (!params.company) return;

		if (state.view === "year") delete params.month;

		frappe
			.call({
				method: `${VACATION_SCHEDULE}.get_${state.view}`,
				args: params,
				freeze: true,
			})
			.then(({ message }) => {
				state.data = message;
				state.view === "year" ? render_year() : render_month();
			});
	}

	function person_html(row) {
		return erpnext.entity.html({
			name: row.employee_name || row.employee,
			sub: row.department,
			key: row.employee,
			route: ["Form", "Employee", row.employee],
			size: 24,
		});
	}

	function days_cell(value) {
		return cint(value) ? `<b>${cint(value)}</b>` : `<span class="text-muted">·</span>`;
	}

	function balance_cell(value) {
		const color = value < 0 ? "red" : value === 0 ? "gray" : "green";

		return `<span class="indicator-pill ${color}">${flt(value, 0)}</span>`;
	}

	function year_balance_cell(y) {
		if (flt(y.used) > flt(y.limit)) {
			return `<span class="indicator-pill red" title="${__("More than the annual {0} days", [
				y.limit,
			])}">${flt(y.balance, 0)}</span>`;
		}

		if (y.balance < 0) {
			return `<span class="indicator-pill orange" title="${__("Taken in advance of accrual")}">${flt(
				y.balance,
				0
			)}</span>`;
		}

		return balance_cell(y.balance);
	}

	// the table takes all the room below it, down to the bottom of the window
	function fit_height($element) {
		const top = $element.length ? $element.offset().top : 0;

		return `${Math.max(320, Math.floor(window.innerHeight - top - 24))}px`;
	}

	function difference_cell(value) {
		if (!cint(value)) return `<span class="text-muted">·</span>`;

		if (value > 0) {
			return `<span class="indicator-pill red" title="${__(
				"Was on vacation per the attendance sheet but no official vacation"
			)}">${cint(value)}</span>`;
		}

		return `<span class="indicator-pill orange" title="${__(
			"More official vacation days than the attendance sheet shows"
		)}">${cint(value)}</span>`;
	}

	function render_year() {
		const rows = state.data.rows || [];

		if (!rows.length) {
			$body.html(`<p class="text-muted">${__("No employees.")}</p>`);
			return;
		}

		if (employee.get_value()) return render_year_person(rows[0]);

		const columns = [
			{
				key: "employee_name",
				label: __("Employee"),
				pin: true,
				html: (row) => person_html(row),
			},
			...MONTHS.map((name, index) => ({
				key: `m${index}`,
				label: name.slice(0, 3),
				align: "right",
				value: (row) => row.months[index].taken,
				html: (row) => days_cell(row.months[index].taken),
			})),
			{
				key: "taken_official",
				label: __("Taken OV"),
				align: "right",
				value: (row) => row.official_taken,
				html: (row) => `<b>${cint(row.official_taken)}</b>`,
			},
			{
				key: "taken_unofficial",
				label: __("Taken UV"),
				align: "right",
				value: (row) => row.unofficial_taken,
				html: (row) => `<b>${cint(row.unofficial_taken)}</b>`,
			},
			{
				key: "difference",
				label: __("UV − OV"),
				align: "right",
				value: (row) => row.difference,
				html: (row) => difference_cell(row.difference),
			},
			{
				key: "accrued",
				label: __("Accrued"),
				align: "right",
				value: (row) => row.months[11].accrued,
				html: (row) => row.months[11].accrued,
			},
			{
				key: "spent",
				label: __("Spent OV"),
				align: "right",
				value: (row) => row.months[11].spent,
				html: (row) => row.months[11].spent,
			},
			{
				key: "balance",
				label: __("Balance OV"),
				align: "right",
				value: (row) => row.months[11].balance,
				html: (row) => balance_cell(row.months[11].balance),
			},
			{
				key: "overdue",
				label: __("Overdue"),
				align: "right",
				value: (row) => row.overdue,
				html: (row) =>
					row.overdue ? `<span class="indicator-pill red">${flt(row.overdue, 0)}</span>` : "",
			},
		];

		$body.html(
			`<p class="text-muted">${__(
				"OV — official vacation (this schedule); UV — vacation per the attendance sheet."
			)}</p><div class="vs-all"></div>`
		);
		new erpnext.DataTable({
			parent: $body.find(".vs-all"),
			storage_key: "vacation-schedule-year-v2",
			max_height: fit_height($body.find(".vs-all")),
			rows,
			columns,
			on_row_click: (row) => {
				employee.set_value(row.employee);
			},
		});
	}

	function render_year_person(row) {
		$body.html(`<div style="margin-bottom: 12px">${person_html(row)}</div>
			<div class="vs-table"></div>
			<h5 style="margin: 24px 0 4px">${__("Work Years")} <small class="text-muted">${__("as of {0}", [
			frappe.datetime.str_to_user(row.as_of),
		])}</small></h5>
			<p class="text-muted">${__(
				"Annual vacation must be given by the end of the work year, at the latest 12 months after it (Law on Vacations, art. 12)."
			)}</p>
			<div class="vs-years"></div>`);
		render_work_years(row);
		new erpnext.DataTable({
			parent: $body.find(".vs-table"),
			storage_key: "vacation-schedule-person",
			max_height: "70vh",
			rows: row.months,
			columns: [
				{
					key: "month",
					label: __("Month"),
					pin: true,
					value: (m) => m.month,
					html: (m) => `<a href="#" data-month="${m.month}">${MONTHS[m.month - 1]}</a>`,
					footer: __("Total"),
				},
				{
					key: "taken",
					label: __("Vacation Days"),
					align: "right",
					html: (m) => days_cell(m.taken),
					footer: sum(row.months, "taken"),
				},
				{
					key: "earned",
					label: __("Earned in Month"),
					align: "right",
					html: (m) => m.earned,
					footer: sum(row.months, "earned"),
				},
				{ key: "accrued", label: __("Accrued (total)"), align: "right", html: (m) => m.accrued },
				{ key: "spent", label: __("Spent (total)"), align: "right", html: (m) => m.spent },
				{
					key: "balance",
					label: __("Balance"),
					align: "right",
					html: (m) => balance_cell(m.balance),
				},
			],
		});
		$body.find("a[data-month]").on("click", (event) => {
			event.preventDefault();
			month.set_value(String($(event.currentTarget).data("month")));
			set_view("month");
		});
	}

	function render_work_years(row) {
		const rows = [...row.work_years].reverse();
		const can_edit = Boolean(state.data.can_edit_initial);

		if (can_edit && cint(row.legacy_opening)) {
			rows.push({ legacy: true, used: row.legacy_opening });
		}

		new erpnext.DataTable({
			parent: $body.find(".vs-years"),
			storage_key: "vacation-schedule-work-years",
			rows,
			columns: [
				{
					key: "work_year",
					label: __("Work Year"),
					pin: true,
					value: (y) => (y.legacy ? 0 : y.work_year),
					html: (y) =>
						y.legacy
							? `<i>${__("Initial used days, year not set")}</i>`
							: `${frappe.datetime.str_to_user(y.from_date)} – ${frappe.datetime.str_to_user(
									y.to_date
							  )}`,
				},
				{
					key: "accrued",
					label: __("Accrued"),
					align: "right",
					html: (y) => (y.legacy ? "" : y.accrued),
				},
				...(can_edit
					? [
							{
								key: "explicit",
								label: __("Initial Used Days"),
								align: "right",
								html: (y) =>
									`${
										y.legacy ? flt(y.used) : flt(y.explicit)
									} <a href="#" class="vs-edit-opening" data-year="${
										y.legacy ? "" : y.work_year
									}" data-days="${y.legacy ? flt(y.used) : flt(y.explicit)}" title="${__(
										"Edit"
									)}"><i class="fa fa-pencil"></i></a>`,
							},
					  ]
					: []),
				{
					key: "used",
					label: __("Used (total)"),
					align: "right",
					html: (y) => (y.legacy ? "" : flt(y.used)),
				},
				{
					key: "balance",
					label: __("Balance"),
					align: "right",
					html: (y) => (y.legacy ? "" : year_balance_cell(y)),
				},
				{
					key: "deadline",
					label: __("Use Not Later Than"),
					html: (y) => (y.legacy ? "" : frappe.datetime.str_to_user(y.deadline)),
				},
				{
					key: "overdue",
					label: __("Overdue"),
					align: "right",
					html: (y) =>
						y.overdue ? `<span class="indicator-pill red">${flt(y.overdue, 0)}</span>` : "",
				},
			],
		});
		$body.find(".vs-edit-opening").on("click", (event) => {
			event.preventDefault();
			const $link = $(event.currentTarget);

			edit_opening(row, $link.data("year"), flt($link.data("days")));
		});
	}

	function edit_opening(row, work_year, days) {
		const dialog = new frappe.ui.Dialog({
			title: work_year
				? __("Initial Used Days — work year {0}", [work_year])
				: __("Initial Used Days — year not set"),
			fields: [
				{
					fieldname: "employee_name",
					fieldtype: "Data",
					label: __("Employee"),
					read_only: 1,
					default: row.employee_name,
				},
				{ fieldname: "days", fieldtype: "Float", label: __("Days"), reqd: 1, default: days },
			],
			primary_action_label: __("Save"),
			primary_action: (values) => {
				frappe
					.call({
						method: `${VACATION_SCHEDULE}.save_opening`,
						args: { employee: row.employee, days: values.days, work_year: work_year || null },
						freeze: true,
					})
					.then(() => {
						dialog.hide();
						load();
					});
			},
		});

		dialog.show();
	}

	function sum(list, key) {
		return list.reduce((total, item) => total + flt(item[key]), 0);
	}

	function render_month() {
		const data = state.data;
		const rows = data.rows || [];

		if (!rows.length) {
			$body.html(`<p class="text-muted">${__("No employees.")}</p>`);
			return;
		}

		const first = frappe.datetime.str_to_obj(data.first);
		const count = frappe.datetime.str_to_obj(data.last).getDate();
		const days = [];

		for (let day = 1; day <= count; day++) {
			const date = new Date(first.getFullYear(), first.getMonth(), day);
			days.push({
				day,
				key: frappe.datetime.obj_to_str(date),
				weekend: [0, 6].includes(date.getDay()),
			});
		}

		const head = days
			.map((d) => `<th class="vs-day ${d.weekend ? "vs-weekend" : ""}">${d.day}</th>`)
			.join("");
		const lines = rows
			.map((row, index) => {
				const cells = days
					.map((d) => {
						const vacation = (row.vacations || []).find(
							(v) => v.from_date <= d.key && d.key <= v.to_date
						);

						return `<td class="vs-cell ${d.weekend ? "vs-weekend" : ""} ${
							vacation ? "vs-vacation" : ""
						}" data-row="${index}" data-date="${d.key}" ${
							vacation ? `data-name="${esc(vacation.name)}"` : ""
						}></td>`;
					})
					.join("");

				return `<tr>
					<td class="vs-person">${person_html(row)}</td>
					<td class="text-right">${row.accrued}</td>
					<td class="text-right">${row.spent}</td>
					<td class="text-right">${balance_cell(row.balance)}</td>
					${cells}
				</tr>`;
			})
			.join("");

		$body.html(`
			<p class="text-muted">${__(
				"Select days in an employee row to register an official vacation; click a vacation to edit it."
			)}</p>
			<div class="vs-scroll"><table class="vs-grid">
				<thead><tr>
					<th class="vs-person">${__("Employee")}</th>
					<th>${__("Accrued")}</th>
					<th>${__("Spent")}</th>
					<th>${__("Balance")}</th>
					${head}
				</tr></thead>
				<tbody>${lines}</tbody>
			</table></div>`);

		bind_grid();
		$body.find(".vs-scroll").css("max-height", fit_height($body.find(".vs-scroll")));
	}

	function bind_grid() {
		const $grid = $body.find(".vs-grid");

		$grid.on("mousedown", ".vs-cell", (event) => {
			const $cell = $(event.currentTarget);
			const row = state.data.rows[cint($cell.data("row"))];

			if ($cell.data("name")) {
				open_dialog(
					row,
					(row.vacations || []).find((v) => v.name === $cell.data("name"))
				);
				return;
			}

			state.drag = { row: cint($cell.data("row")), from: $cell.data("date"), to: $cell.data("date") };
			paint();
			event.preventDefault();
		});
		$grid.on("mouseover", ".vs-cell", (event) => {
			const $cell = $(event.currentTarget);

			if (state.drag && state.drag.row === cint($cell.data("row")) && !$cell.data("name")) {
				state.drag.to = $cell.data("date");
				paint();
			}
		});
		$(document)
			.off("mouseup.vacation_schedule")
			.on("mouseup.vacation_schedule", () => {
				if (!state.drag) return;

				const { row, from, to } = state.drag;

				state.drag = null;
				paint();
				open_dialog(state.data.rows[row], null, from <= to ? from : to, from <= to ? to : from);
			});
	}

	function paint() {
		$body.find(".vs-cell").removeClass("vs-selected");

		if (!state.drag) return;

		const low = state.drag.from <= state.drag.to ? state.drag.from : state.drag.to;
		const high = state.drag.from <= state.drag.to ? state.drag.to : state.drag.from;

		$body
			.find(`.vs-cell[data-row="${state.drag.row}"]`)
			.filter((_i, el) => $(el).data("date") >= low && $(el).data("date") <= high)
			.addClass("vs-selected");
	}

	function open_dialog(row, vacation, from, to) {
		const dialog = new frappe.ui.Dialog({
			title: vacation ? __("Official Vacation {0}", [vacation.name]) : __("New Official Vacation"),
			fields: [
				{
					fieldname: "employee_name",
					fieldtype: "Data",
					label: __("Employee"),
					read_only: 1,
					default: row.employee_name,
				},
				{
					fieldname: "from_date",
					fieldtype: "Date",
					label: __("First Day"),
					reqd: 1,
					default: vacation ? vacation.from_date : from,
					change: () => show_days(),
				},
				{
					fieldname: "to_date",
					fieldtype: "Date",
					label: __("Last Day"),
					reqd: 1,
					default: vacation ? vacation.to_date : to,
					change: () => show_days(),
				},
				{ fieldname: "days", fieldtype: "Int", label: __("Calendar Days"), read_only: 1 },
				{
					fieldname: "note",
					fieldtype: "Small Text",
					label: __("Note"),
					default: vacation && vacation.note,
				},
			],
			primary_action_label: __("Save"),
			primary_action: (values) => {
				frappe
					.call({
						method: `${VACATION_SCHEDULE}.save_vacation`,
						args: {
							employee: row.employee,
							from_date: values.from_date,
							to_date: values.to_date,
							note: values.note,
							name: vacation && vacation.name,
						},
						freeze: true,
					})
					.then(() => {
						dialog.hide();
						load();
					});
			},
		});

		function show_days() {
			const from_date = dialog.get_value("from_date");
			const to_date = dialog.get_value("to_date");

			if (from_date && to_date) {
				dialog.set_value("days", frappe.datetime.get_diff(to_date, from_date) + 1);
			}
		}

		if (vacation) {
			dialog.set_secondary_action_label(__("Delete"));
			dialog.set_secondary_action(() => {
				frappe.confirm(__("Delete this vacation?"), () => {
					frappe
						.call({
							method: `${VACATION_SCHEDULE}.delete_vacation`,
							args: { name: vacation.name },
							freeze: true,
						})
						.then(() => {
							dialog.hide();
							load();
						});
				});
			});
		}

		dialog.show();
		show_days();
	}

	function inject_styles() {
		if (document.getElementById("vacation-schedule-styles")) return;

		$(`<style id="vacation-schedule-styles">
			.vs-reset { position: absolute; right: 8px; top: 50%; transform: translateY(-50%); z-index: 2;
				cursor: pointer; color: var(--text-muted); display: none; }
			.vs-reset:hover { color: var(--text-color); }
			.vs-scroll { overflow: auto; max-height: 72vh; }
			.vs-grid { border-collapse: separate; border-spacing: 0; font-size: 12px; user-select: none; }
			.vs-grid th, .vs-grid td { border: 1px solid var(--border-color); padding: 4px 6px; background: var(--card-bg); }
			.vs-grid thead th { position: sticky; top: 0; z-index: 2; text-align: center; }
			.vs-grid .vs-person { position: sticky; left: 0; z-index: 1; min-width: 220px; }
			.vs-grid thead .vs-person { z-index: 3; }
			.vs-day, .vs-cell { min-width: 26px; width: 26px; text-align: center; padding: 4px 0 !important; }
			.vs-cell { cursor: crosshair; }
			.vs-weekend { background: var(--control-bg) !important; }
			.vs-vacation { background: var(--green-300) !important; cursor: pointer; }
			.vs-selected { background: var(--blue-200) !important; }
		</style>`).appendTo(document.head);
	}
};
