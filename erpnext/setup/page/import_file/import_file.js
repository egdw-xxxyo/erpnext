// Центр імпорту: файли → розпізнавання скрипту → перегляд → що зміниться → імпорт.
// Кожен файл — окремий запуск зі своєю карткою; «Імпортувати все» проводить готові по черзі,
// бо різні скрипти можуть писати в ту саму картку працівника.

const IMPORT_CENTER = "erpnext.import_center.engine";

frappe.pages["import-file"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("File Import"),
		single_column: true,
	});
	const state = { items: [], queue: [], seq: 0 };
	const $body = $(`<div class="import-center" style="padding: 16px 24px"></div>`).appendTo(page.main);

	page.set_secondary_action(__("New Import"), () => reset(), "refresh");

	frappe.realtime.on("import_center_progress", (msg) => {
		const item = state.items.find((i) => i.run && i.run === msg.run);
		if (!item) return;
		if (msg.failed) return load(item);
		if (msg.percent !== undefined) set_bar(item, msg.stage, msg.percent, msg.message);
		if (msg.done) load(item);
	});

	reset();

	function esc(text) {
		return frappe.utils.escape_html(text == null ? "" : String(text));
	}

	function reset() {
		state.items = [];
		state.queue = [];
		render_page();
	}

	function render_page() {
		$body.html(`
			<div class="ic-intro" style="max-width: 640px">
				<p class="text-muted">${__(
					"Upload one or several files: the system recognises the type of each and picks the import script."
				)}</p>
			</div>
			<div class="ic-toolbar" style="margin-bottom: 14px">
				<button class="btn btn-default btn-sm ic-upload"><i class="fa fa-upload"></i> ${__("Choose Files")}</button>
				<button class="btn btn-primary btn-sm ic-import-all" style="margin-left: 6px; display: none">
					<i class="fa fa-check"></i> ${__("Import All")}</button>
			</div>
			<div class="ic-list"></div>`);
		$body.find(".ic-upload").on("click", pick_files);
		$body.find(".ic-import-all").on("click", import_all);
	}

	function pick_files() {
		new frappe.ui.FileUploader({
			doctype: "Import Run",
			make_attachments_public: false,
			allow_multiple: true,
			restrictions: { allowed_file_types: [".pdf", ".xlsx", ".csv"] },
			disable_file_browser: true,
			on_success: (file) => add_item(file),
		});
	}

	function add_item(file) {
		const item = {
			key: ++state.seq,
			file_url: file.file_url,
			file_name: file.file_name || decodeURIComponent(file.file_url.split("/").pop()),
			run: null,
			data: null,
		};
		item.$card = $(`
			<div class="ic-item" style="border: 1px solid var(--border-color); border-radius: var(--border-radius-md);
				padding: 12px 16px; margin-bottom: 12px">
				<div class="ic-item-head" style="display: flex; align-items: center; gap: 8px">
					<i class="fa fa-file-text-o text-muted"></i>
					<b class="ic-item-name" style="flex: 1"></b>
					<button class="btn btn-xs btn-default ic-remove" title="${esc(__("Remove from the list"))}">
						<i class="fa fa-times"></i></button>
				</div>
				<div class="ic-item-body" style="margin-top: 8px"></div>
			</div>`).appendTo($body.find(".ic-list"));
		item.$card.find(".ic-item-name").text(item.file_name);
		item.$el = item.$card.find(".ic-item-body");
		item.$card.find(".ic-remove").on("click", () => remove_item(item));
		state.items.push(item);
		register(item);
	}

	function remove_item(item) {
		state.items = state.items.filter((i) => i !== item);
		state.queue = state.queue.filter((i) => i !== item);
		item.$card.remove();
		update_toolbar();
	}

	function register(item, script) {
		item.$el.html(`<p class="text-muted">${__("Reading the file")}…</p>`);
		frappe
			.call({ method: `${IMPORT_CENTER}.register_upload`, args: { file_url: item.file_url, script } })
			.then(({ message }) => {
				if (!message.candidates.length) {
					item.$el.html(
						`<div class="alert alert-warning" style="margin: 0">${esc(message.message)}</div>`
					);
					return update_toolbar();
				}
				if (!message.run) return render_choice(item, message);
				item.run = message.run;
				load(item);
			})
			.catch(() =>
				item.$el.html(
					`<div class="alert alert-danger" style="margin: 0">${__(
						"The file could not be read"
					)}</div>`
				)
			);
	}

	function render_choice(item, message) {
		const rows = message.candidates
			.map(
				(c) =>
					`<button class="btn btn-default btn-sm ic-pick" data-script="${esc(
						c.name
					)}" style="display:block;margin-bottom:6px">${esc(c.title)}</button>`
			)
			.join("");
		item.$el.html(`<p>${__("Several scripts match this file. Choose one:")}</p>${rows}`);
		item.$el.find(".ic-pick").on("click", function () {
			register(item, this.dataset.script);
		});
	}

	function load(item) {
		frappe.call({ method: `${IMPORT_CENTER}.get_run`, args: { run: item.run } }).then(({ message }) => {
			item.data = message;
			render(item);
			update_toolbar();
			if (state.queue[0] === item && ["Done", "Failed"].includes(message.status)) {
				state.queue.shift();
				next_in_queue();
			}
		});
	}

	function bar(stage, label) {
		return `<div class="ic-bar" data-stage="${stage}" style="margin:10px 0">
			<div class="small text-muted ic-bar-text">${label}</div>
			<div class="progress" style="height:10px"><div class="progress-bar" style="width:0%"></div></div>
		</div>`;
	}

	function set_bar(item, stage, percent, message) {
		const $bar = item.$el.find(`.ic-bar[data-stage="${stage}"]`);
		$bar.find(".progress-bar").css("width", `${cint(percent)}%`);
		if (message) $bar.find(".ic-bar-text").text(message);
	}

	function render(item) {
		const data = item.data;
		const script = data.script;
		const head = `
			<h5 style="margin: 0 0 4px">${esc(__(script.title))}</h5>
			${script.description ? `<p class="text-muted">${esc(__(script.description))}</p>` : ""}`;
		const missing = script.missing_permissions || [];

		if (missing.length) {
			return item.$el.html(`${head}<div class="alert alert-danger">
				<b>${__("You cannot import this file")}</b> — ${__("missing permissions")}:
				<ul>${missing.map((m) => `<li>${esc(__(m.ptype))} · ${esc(__(m.doctype))}</li>`).join("")}</ul></div>`);
		}

		if (data.status === "Uploaded") {
			item.$el.html(`${head}${bar("parse", __("Reading the file"))}`);
			return start_parse(item);
		}

		if (data.status === "Parsing") {
			item.$el.html(`${head}${bar("parse", __("Reading the file"))}`);
			return set_bar(item, "parse", data.progress, data.stage);
		}

		if (data.status === "Importing") {
			item.$el.html(`${head}${bar("import", __("Importing"))}`);
			return set_bar(item, "import", data.progress, data.stage);
		}

		if (data.status === "Failed") {
			return item.$el
				.html(
					`${head}<div class="alert alert-danger">${esc(data.error)}</div>
				<button class="btn btn-default btn-sm ic-retry">${__("Try Again")}</button>`
				)
				.find(".ic-retry")
				.on("click", () => {
					item.run = null;
					item.data = null;
					register(item);
				});
		}

		if (data.status === "Done") {
			const stats = Object.entries(data.stats || {})
				.map(([k, v]) => `<li>${esc(__(k))}: <b>${esc(v)}</b></li>`)
				.join("");
			return item.$el.html(
				`${head}<div class="alert alert-success">${__("Import finished")}</div><ul>${stats}</ul>`
			);
		}

		render_parsed(item, head);
	}

	function show_value(value) {
		return /^\d{4}-\d{2}-\d{2}$/.test(value || "") ? frappe.datetime.str_to_user(value) : value;
	}

	function change_fields_html(script) {
		if (!script.change_fields.length) return "";
		return `<p class="text-muted" style="margin-top:12px">${__(
			"Fields that will change"
		)}:</p><ul>${script.change_fields
			.map(
				(f) =>
					`<li>${esc(__(f.doctype))} → ${esc(__(f.label))} <span class="text-muted">(${esc(
						__(f.mode)
					)})</span></li>`
			)
			.join("")}</ul>`;
	}

	function start_parse(item) {
		frappe
			.call({ method: `${IMPORT_CENTER}.start_parse`, args: { run: item.run } })
			.then(() => load(item));
	}

	function change_count(data) {
		return (data.plan || []).reduce((n, i) => n + (i.changes || []).length, 0);
	}

	function is_ready(item) {
		const data = item.data;
		if (!data || data.status !== "Parsed" || (data.script.missing_permissions || []).length) return false;
		return change_count(data) > 0 && !(data.plan || []).some((i) => !i.name);
	}

	function render_parsed(item, head) {
		const data = item.data;
		const parsed = data.parsed || {};
		const sections = (data.script.preview_config || {}).sections || [];
		const warnings = (parsed.warnings || [])
			.map((w) => `<div class="alert alert-warning" style="margin-bottom:6px">${esc(w)}</div>`)
			.join("");
		const preview = sections.map((s) => section_html(s, parsed)).join("");
		const plan = plan_html(data.plan || []);
		const changes = change_count(data);
		const waiting = state.queue.includes(item);

		item.$el.html(`${head}${change_fields_html(data.script)}${warnings}${preview}${plan}
			<div style="margin-top:14px">
				<button class="btn btn-primary btn-sm ic-import" ${is_ready(item) && !waiting ? "" : "disabled"}>
					<i class="fa fa-check"></i> ${__("Import")}${changes ? ` (${changes})` : ""}</button>
				${
					waiting
						? `<span class="text-muted small" style="margin-left:8px">${__(
								"Waiting for the previous import"
						  )}</span>`
						: ""
				}
			</div>${bar("import", __("Importing"))}`);
		item.$el.find(".ic-bar[data-stage=import]").hide();
		item.$el.find(".ic-import").on("click", () => start_import(item));
	}

	function start_import(item) {
		item.$el.find(".ic-import").prop("disabled", true);
		item.$el.find(".ic-bar[data-stage=import]").show();
		frappe
			.call({
				method: `${IMPORT_CENTER}.start_import`,
				args: { run: item.run, plan_hash: item.data.plan_hash },
			})
			.then(() => load(item))
			.catch(() => {
				if (state.queue[0] === item) {
					state.queue.shift();
					next_in_queue();
				}
				load(item);
			});
	}

	function import_all() {
		state.queue = state.items.filter(is_ready);
		state.queue.forEach((item) => render(item));
		update_toolbar();
		next_in_queue();
	}

	function next_in_queue() {
		const item = state.queue[0];
		if (!item) return update_toolbar();
		if (!is_ready(item)) {
			state.queue.shift();
			return next_in_queue();
		}
		render(item);
		start_import(item);
	}

	function update_toolbar() {
		const ready = state.items.filter(is_ready).length;
		$body
			.find(".ic-import-all")
			.toggle(ready > 1 || state.queue.length > 0)
			.prop("disabled", state.queue.length > 0)
			.html(`<i class="fa fa-check"></i> ${__("Import All")}${ready ? ` (${ready})` : ""}`);
	}

	function section_html(section, parsed) {
		const source = parsed[section.source];
		const title = section.title ? `<h6 style="margin-top:14px">${esc(__(section.title))}</h6>` : "";

		if (section.kind === "key_value") {
			return `${title}<table class="table table-bordered table-sm" style="max-width:560px">${(
				section.columns || Object.keys(source || {})
			)
				.map((c) => {
					const key = typeof c === "string" ? c : c.key;
					const label = typeof c === "string" ? c : c.label;
					return `<tr><td class="text-muted" style="width:45%">${esc(__(label))}</td><td>${esc(
						show_value((source || {})[key])
					)}</td></tr>`;
				})
				.join("")}</table>`;
		}

		if (section.kind === "grid") {
			const rows = source || [];
			const years = [...new Set(rows.map((r) => r.year))].sort();
			const cell = (y, m) => (rows.find((r) => r.year === y && r.month === m) || {}).days;
			return `${title}<div style="overflow-x:auto"><table class="table table-bordered table-sm" style="font-size:12px">
				<tr><th></th>${[...Array(12).keys()].map((m) => `<th>${m + 1}</th>`).join("")}</tr>
				${years
					.map(
						(y) =>
							`<tr><th>${y}</th>${[...Array(12).keys()]
								.map((m) => `<td>${cell(y, m + 1) ?? ""}</td>`)
								.join("")}</tr>`
					)
					.join("")}</table></div>`;
		}

		const cols = section.columns || [];
		return `${title}<table class="table table-bordered table-sm"><tr>${cols
			.map((c) => `<th>${esc(__(c.label || c))}</th>`)
			.join("")}</tr>${(source || [])
			.slice(0, section.max_rows || 50)
			.map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c.key || c])}</td>`).join("")}</tr>`)
			.join("")}</table>`;
	}

	function plan_html(plan) {
		if (!plan.length) return "";
		return `<h6 style="margin-top:18px">${__("What will change")}</h6>${plan
			.map((item) => {
				const who = item.name
					? erpnext.entity.employee({ name: item.name, employee_name: item.label }, { size: 24 })
					: `<b>${esc(item.label)}</b>`;
				const problem = item.problem
					? `<div class="alert ${
							item.name ? "alert-warning" : "alert-danger"
					  }" style="margin:6px 0">${esc(item.problem)}</div>`
					: "";
				const rows = (item.changes || [])
					.map(
						(c) =>
							`<tr><td>${esc(c.label || c.field)}</td><td class="text-muted">${esc(
								c.old ?? "—"
							)}</td><td><b>${esc(c.new)}</b></td></tr>`
					)
					.join("");
				const table = rows
					? `<table class="table table-bordered table-sm" style="max-width:560px"><tr><th>${__(
							"Field"
					  )}</th><th>${__("Now")}</th><th>${__("Will be")}</th></tr>${rows}</table>`
					: item.name
					? `<p class="text-muted">${__("Nothing to change")}</p>`
					: "";
				const same = item.unchanged
					? `<p class="small text-muted">${__("Unchanged: {0}", [item.unchanged])}</p>`
					: "";
				return `<div style="margin-top:10px">${who}${problem}${table}${same}</div>`;
			})
			.join("")}`;
	}
};
