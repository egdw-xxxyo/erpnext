const SIM_METHOD = "erpnext.manufacturing.flow.simulator";
const SIM_ACTIONS = ["Scan", "Field", "OTDR", "New Unit"];
const SIM_UNIT = "{unit}";

const sim_esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
const sim_num = (value) => format_number(flt(value, 3), null, flt(value, 3) % 1 ? 1 : 0);

const sim_css = `
.rs-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.rs-bar select,.rs-bar input{width:auto;min-width:180px}
.rs-step{border:1px solid var(--border-color);border-radius:8px;margin-bottom:8px;background:var(--card-bg)}
.rs-step.active{border-color:var(--primary)}
.rs-row{display:flex;gap:6px;align-items:center;padding:6px 8px;flex-wrap:wrap}
.rs-row .form-control{height:28px;padding:2px 8px;font-size:var(--text-sm);width:auto}
.rs-row [data-k=code]{min-width:200px}
.rs-row [data-k=note]{flex:1;min-width:120px}
.rs-n{font-weight:600;min-width:22px;color:var(--text-muted)}
.rs-tools{margin-left:auto;display:flex;gap:2px}
.rs-result{border-top:1px dashed var(--border-color);padding:6px 10px 8px 36px;font-size:var(--text-sm)}
.rs-msg{white-space:pre-line}
.rs-ok{color:var(--green-600)}.rs-fail{color:var(--red-600)}
.rs-meta{color:var(--text-muted);margin-top:2px}
.rs-tag{display:inline-block;border-radius:6px;padding:0 6px;margin:2px 4px 0 0;background:var(--bg-gray)}
.rs-hook{background:var(--bg-purple)}.rs-hook.err{background:var(--bg-red)}
.rs-doc{background:var(--bg-blue)}
.rs-chips{display:flex;gap:4px;flex-wrap:wrap;margin:8px 0}
.rs-chips .btn{padding:1px 8px}
.rs-chips b{margin-right:4px;align-self:center;font-size:var(--text-sm);color:var(--text-muted)}
`;

const sim_state = (frm) => frm.__sim;

const sim_new_step = (sim, action, extra = {}) => ({
	action,
	post: sim.steps.length ? sim.steps[sim.steps.length - 1].post : sim.palette.posts[0]?.post || "",
	code: "",
	field_key: "",
	value: "",
	distance: "",
	note: "",
	...extra,
});

const sim_post_options = (sim, current) => {
	const route = sim.palette.posts.map((p) => p.post);
	const others = sim.palette.workplaces.filter((w) => !route.includes(w));
	const option = (name, label) =>
		`<option value="${sim_esc(name)}" ${name === current ? "selected" : ""}>${sim_esc(label)}</option>`;
	return [
		`<optgroup label="${sim_esc(__("Route posts"))}">`,
		...sim.palette.posts.map((p) => option(p.post, `${p.post} · ${p.stages.join(", ")}`)),
		"</optgroup>",
		`<optgroup label="${sim_esc(__("Other workplaces"))}">`,
		...others.map((w) => option(w, w)),
		"</optgroup>",
	].join("");
};

const sim_codes = (sim) => [
	{ code: SIM_UNIT, label: __("Last unit of the run") },
	...sim.palette.commands,
	...sim.palette.workstations,
	...sim.palette.parts.flatMap((p) => p.codes.map((code) => ({ code, label: p.item_code }))),
];

const sim_select = (key, options, current) =>
	`<select class="form-control" data-k="${key}">${options
		.map(
			([value, label]) =>
				`<option value="${sim_esc(value)}" ${value === current ? "selected" : ""}>${sim_esc(
					label
				)}</option>`
		)
		.join("")}</select>`;

const sim_input = (key, value, placeholder, type = "text") =>
	`<input class="form-control" data-k="${key}" type="${type}" value="${sim_esc(
		value
	)}" placeholder="${sim_esc(placeholder)}" ${key === "code" ? 'list="rs-codes"' : ""}>`;

const sim_inputs = (sim, step) =>
	({
		Scan: [sim_input("code", step.code, __("Code"))],
		Field: [
			sim_select(
				"field_key",
				[["", __("Field")], ...sim.palette.fields.map((f) => [f.key, f.label])],
				step.field_key
			),
			sim_input("value", step.value, __("Value")),
		],
		OTDR: [
			sim_input("code", step.code, __("Unit code")),
			sim_input("value", step.value, __("Loss, dB")),
			sim_input("distance", step.distance, __("Distance, km")),
		],
		"New Unit": [sim_input("value", step.value, __("Marked as (optional)"))],
	}[step.action]);

const sim_hook_html = (hook) =>
	`<span class="rs-tag rs-hook ${hook.error ? "err" : ""}" title="${sim_esc(
		JSON.stringify(hook.error || hook.result || {})
	)}">${sim_esc(hook.hook)} · ${sim_esc(__(hook.event))}${
		hook.error ? ` · ${sim_esc(hook.error)}` : ""
	}</span>`;

const sim_doc_html = (doc) =>
	`<div><a class="rs-tag rs-doc">${sim_esc(__(doc.doctype))} ${sim_esc(doc.name)}</a> ${sim_esc(
		doc.purpose ? __(doc.purpose) : ""
	)} ${doc.items
		.map(
			(i) =>
				`${sim_esc(i.item_code)} × ${sim_num(i.qty)}${i.batch_no ? ` (${sim_esc(i.batch_no)})` : ""}${
					i.from || i.to ? `: ${sim_esc(i.from || "—")} → ${sim_esc(i.to || "—")}` : ""
				}`
		)
		.join("; ")}</div>`;

const sim_unit_html = (unit) =>
	unit
		? `<div class="rs-meta">${sim_esc(unit.name)} · ${sim_esc(__(unit.status, null, "Production Unit"))}${
				unit.current_operation ? ` · ${sim_esc(unit.current_operation)}` : ""
		  }${unit.serial_no ? ` · ${sim_esc(unit.serial_no)}` : ""}${
				unit.components.length
					? ` · ${unit.components
							.map(
								(c) =>
									`${sim_esc(c.item_code)} ${sim_num(c.qty)}${
										c.batch_no ? ` (${sim_esc(c.batch_no)})` : ""
									}`
							)
							.join(", ")}`
					: ""
		  }</div>`
		: "";

const sim_result_html = (result) =>
	result
		? `<div class="rs-result">
			<div class="rs-msg ${result.success ? "rs-ok" : "rs-fail"}">${sim_esc(
				result.success ? result.message || __("Done") : result.error || __("Failed")
		  )}</div>
			${
				result.session
					? `<div class="rs-meta">${sim_esc(result.session.state_label || __("No state"))}${
							result.session.commands.length
								? ` · ${result.session.commands.map((c) => sim_esc(c.label)).join(", ")}`
								: ""
					  }${
							result.session.fields.length
								? ` · ${result.session.fields
										.map((f) => `${sim_esc(f.label)}: ${sim_esc(f.value)}`)
										.join(", ")}`
								: ""
					  }</div>`
					: ""
			}
			${result.hooks.length ? `<div>${result.hooks.map(sim_hook_html).join("")}</div>` : ""}
			${sim_unit_html(result.unit)}
			${result.documents.map(sim_doc_html).join("")}
		</div>`
		: "";

const sim_step_html = (sim, step, i) => `
	<div class="rs-step ${i === sim.active ? "active" : ""}" data-i="${i}">
		<div class="rs-row">
			<span class="rs-n">${i + 1}</span>
			${sim_select(
				"action",
				SIM_ACTIONS.map((a) => [a, __(a)]),
				step.action
			)}
			${
				step.action === "New Unit"
					? ""
					: `<select class="form-control" data-k="post">${sim_post_options(
							sim,
							step.post
					  )}</select>`
			}
			${sim_inputs(sim, step).join("")}
			${sim_input("note", step.note, __("Note"))}
			<span class="rs-tools">
				<button class="btn btn-xs btn-default" data-move="-1" title="${sim_esc(__("Up"))}">↑</button>
				<button class="btn btn-xs btn-default" data-move="1" title="${sim_esc(__("Down"))}">↓</button>
				<button class="btn btn-xs btn-default" data-drop title="${sim_esc(__("Remove"))}">×</button>
			</span>
		</div>
		${sim_result_html(sim.results[i])}
	</div>`;

const sim_chips_html = (sim) => {
	const step = sim.steps[sim.active];
	const post = step?.post || sim.palette.posts[0]?.post;
	const stages = (sim.palette.posts.find((p) => p.post === post)?.stages || []).map((s) => parseInt(s));
	const parts = sim.palette.parts.filter((p) => stages.includes(p.stage_no));
	const chip = (code, label) =>
		`<button class="btn btn-xs btn-default" data-chip="${sim_esc(code)}" title="${sim_esc(
			label
		)}">${sim_esc(label && label !== code ? `${label}` : code)}</button>`;
	return `
		<div class="rs-chips"><b>${sim_esc(__("Add step"))}:</b>
			${SIM_ACTIONS.map(
				(a) => `<button class="btn btn-xs btn-secondary" data-add="${a}">+ ${sim_esc(__(a))}</button>`
			).join("")}
		</div>
		<div class="rs-chips"><b>${sim_esc(__("Scan at {0}", [post || "—"]))}:</b>
			${chip(SIM_UNIT, __("Last unit"))}
			${sim.palette.commands
				.filter((c) => c.code.startsWith("CMD-PU-"))
				.map((c) => chip(c.code, c.label))
				.join("")}
			${sim.palette.workstations.map((w) => chip(w.code, w.label)).join("")}
			${parts.flatMap((p) => p.codes.map((code) => chip(code, `${p.item_code}: ${code}`))).join("")}
		</div>`;
};

const sim_render = (frm) => {
	const sim = sim_state(frm);
	const body = sim.dialog.fields_dict.body.$wrapper;
	body.html(`
		<style>${sim_css}</style>
		<datalist id="rs-codes">${sim_codes(sim)
			.map((c) => `<option value="${sim_esc(c.code)}">${sim_esc(c.label)}</option>`)
			.join("")}</datalist>
		<div class="rs-bar">
			<select class="form-control" data-bar="scenario">
				<option value="">${sim_esc(__("New scenario"))}</option>
				${sim.scenarios
					.map(
						(s) =>
							`<option value="${sim_esc(s.name)}" ${
								s.name === sim.scenario ? "selected" : ""
							}>${sim_esc(s.scenario_name)}</option>`
					)
					.join("")}
			</select>
			<input class="form-control" data-bar="employee" list="rs-employees" value="${sim_esc(
				sim.employee
			)}" placeholder="${sim_esc(__("Employee"))}">
			<datalist id="rs-employees">${sim.employees
				.map((e) => `<option value="${sim_esc(e.name)}">${sim_esc(e.employee_name)}</option>`)
				.join("")}</datalist>
			<button class="btn btn-sm btn-primary" data-bar="run" ${sim.busy ? "disabled" : ""}>${sim_esc(
		sim.busy ? __("Running…") : __("Run")
	)}</button>
			<button class="btn btn-sm btn-default" data-bar="save">${sim_esc(__("Save"))}</button>
			<button class="btn btn-sm btn-default" data-bar="save_as">${sim_esc(__("Save as New"))}</button>
			<span class="text-muted small">${sim_esc(
				__("Every run replays all steps on live data and rolls everything back")
			)}</span>
		</div>
		${sim_chips_html(sim)}
		<div class="rs-steps">${sim.steps.map((step, i) => sim_step_html(sim, step, i)).join("")}</div>
	`);
};

const sim_set = (frm, changes) => {
	Object.assign(sim_state(frm), changes);
	sim_render(frm);
};

const sim_steps_payload = (sim) =>
	sim.steps.map((step, i) => ({ ...step, idx: i + 1, distance: flt(step.distance) || null }));

const sim_run = (frm) => {
	const sim = sim_state(frm);
	sim_set(frm, { busy: true });
	return frappe
		.xcall(`${SIM_METHOD}.run_steps`, {
			steps: JSON.stringify(sim_steps_payload(sim)),
			employee: sim.employee || null,
		})
		.then((results) => sim_set(frm, { results, busy: false }))
		.catch(() => sim_set(frm, { busy: false }));
};

const sim_doc = (frm, sim, name) => ({
	doctype: "Flow Scenario",
	scenario_name: name,
	route: frm.doc.name,
	employee: sim.employee || null,
	steps: sim_steps_payload(sim).map(({ idx, ...row }) => ({ ...row, doctype: "Flow Scenario Step" })),
});

const sim_load_scenarios = (frm) =>
	frappe.db
		.get_list("Flow Scenario", {
			filters: { route: frm.doc.name },
			fields: ["name", "scenario_name"],
			order_by: "modified desc",
			limit: 100,
		})
		.then((scenarios) => sim_set(frm, { scenarios }));

const sim_save_as = (frm) =>
	frappe.prompt(
		{ fieldname: "name", fieldtype: "Data", label: __("Scenario Name"), reqd: 1 },
		({ name }) =>
			frappe
				.xcall("frappe.client.insert", { doc: sim_doc(frm, sim_state(frm), name) })
				.then((doc) => sim_load_scenarios(frm).then(() => sim_set(frm, { scenario: doc.name })))
				.then(() => frappe.show_alert({ message: __("Scenario saved"), indicator: "green" })),
		__("Save as New")
	);

const sim_save = (frm) => {
	const sim = sim_state(frm);
	if (!sim.scenario) return sim_save_as(frm);
	return frappe
		.xcall("frappe.client.get", { doctype: "Flow Scenario", name: sim.scenario })
		.then((doc) =>
			frappe.xcall("frappe.client.save", {
				doc: { ...doc, ...sim_doc(frm, sim, doc.scenario_name) },
			})
		)
		.then(() => frappe.show_alert({ message: __("Scenario saved"), indicator: "green" }));
};

const sim_open_scenario = (frm, name) =>
	name
		? frappe.xcall("frappe.client.get", { doctype: "Flow Scenario", name }).then((doc) =>
				sim_set(frm, {
					scenario: name,
					employee: doc.employee || sim_state(frm).employee,
					steps: doc.steps.map(({ action, post, code, field_key, value, distance, note }) => ({
						action,
						post: post || "",
						code: code || "",
						field_key: field_key || "",
						value: value || "",
						distance: distance || "",
						note: note || "",
					})),
					results: [],
					active: 0,
				})
		  )
		: sim_set(frm, { scenario: null, steps: [], results: [], active: 0 });

const sim_move = (list, from, to) =>
	to < 0 || to >= list.length
		? list
		: list.map((row, i) => (i === from ? list[to] : i === to ? list[from] : row));

const sim_bind = (frm) => {
	const wrapper = sim_state(frm).dialog.fields_dict.body.$wrapper;
	const index = (el) => parseInt($(el).closest(".rs-step").attr("data-i"));
	const edit = (i, key, value) => {
		const sim = sim_state(frm);
		const steps = sim.steps.map((step, n) => (n === i ? { ...step, [key]: value } : step));
		Object.assign(sim, { steps, active: i });
		if (key === "action" || key === "post") sim_render(frm);
	};
	wrapper.on("change input", "[data-k]", (e) => edit(index(e.target), e.target.dataset.k, e.target.value));
	wrapper.on("focusin", ".rs-step", (e) => {
		const i = index(e.target);
		if (sim_state(frm).active === i) return;
		sim_state(frm).active = i;
		wrapper.find(".rs-step").removeClass("active");
		$(e.currentTarget).addClass("active");
		wrapper.find(".rs-chips").first().parent().find(".rs-chips").remove();
		wrapper.find(".rs-bar").after(sim_chips_html(sim_state(frm)));
	});
	wrapper.on("click", "[data-move]", (e) => {
		const i = index(e.currentTarget);
		const to = i + parseInt(e.currentTarget.dataset.move);
		const sim = sim_state(frm);
		sim_set(frm, { steps: sim_move(sim.steps, i, to), results: [], active: to });
	});
	wrapper.on("click", "[data-drop]", (e) => {
		const i = index(e.currentTarget);
		const sim = sim_state(frm);
		sim_set(frm, {
			steps: sim.steps.filter((_s, n) => n !== i),
			results: sim.results.filter((_r, n) => n !== i),
			active: Math.max(0, i - 1),
		});
	});
	wrapper.on("click", "[data-add]", (e) => {
		const sim = sim_state(frm);
		const steps = [...sim.steps, sim_new_step(sim, e.currentTarget.dataset.add)];
		sim_set(frm, { steps, active: steps.length - 1 });
	});
	wrapper.on("click", "[data-chip]", (e) => {
		const sim = sim_state(frm);
		const post = sim.steps[sim.active]?.post;
		const steps = [
			...sim.steps,
			sim_new_step(sim, "Scan", { code: e.currentTarget.dataset.chip, post: post || "" }),
		];
		sim_set(frm, { steps, active: steps.length - 1 });
	});
	wrapper.on("change", "[data-bar=scenario]", (e) => sim_open_scenario(frm, e.target.value));
	wrapper.on("change", "[data-bar=employee]", (e) => (sim_state(frm).employee = e.target.value));
	wrapper.on("click", "[data-bar=run]", () => sim_run(frm));
	wrapper.on("click", "[data-bar=save]", () => sim_save(frm));
	wrapper.on("click", "[data-bar=save_as]", () => sim_save_as(frm));
};

const open_simulator = (frm) =>
	Promise.all([
		frappe.xcall(`${SIM_METHOD}.palette`, { route: frm.doc.name }),
		frappe.db.get_list("Employee", {
			filters: { status: "Active" },
			fields: ["name", "employee_name"],
			limit: 500,
		}),
	]).then(([palette, employees]) => {
		const dialog = new frappe.ui.Dialog({
			title: __("Route Simulator: {0}", [frm.doc.route_name || frm.doc.name]),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
		});
		dialog.$wrapper.find(".modal-dialog").css({ maxWidth: "96vw", width: "96vw" });
		frm.__sim = {
			dialog,
			palette,
			employees,
			employee: palette.employee || "",
			scenarios: [],
			scenario: null,
			steps: [],
			results: [],
			active: 0,
			busy: false,
		};
		sim_bind(frm);
		sim_render(frm);
		sim_load_scenarios(frm);
		dialog.show();
	});

frappe.ui.form.on("Process Route", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Simulator"), () => open_simulator(frm));
	},
});
