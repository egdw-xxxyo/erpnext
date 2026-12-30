const SIM_METHOD = "erpnext.manufacturing.flow.simulator";
const SIM_ACTIONS = ["Scan", "Field", "OTDR", "New Unit", "Tick", "Printer"];
const PRINTING_METHOD = "erpnext.manufacturing.flow.printing";
const SIM_UNIT = "{unit}";

const sim_esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
const sim_num = (value) => format_number(flt(value, 3), null, flt(value, 3) % 1 ? 1 : 0);
const sim_text = (html) =>
	$("<div>")
		.html(html || "")
		.text()
		.trim();

const sim_css = `
.rs-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.rs-bar select,.rs-bar input{width:auto;min-width:200px}
.rs-main{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:16px;align-items:start}
.rs-col{max-height:74vh;overflow:auto;padding-right:4px}
.rs-summary{display:flex;gap:12px;align-items:center;margin-bottom:8px;font-size:var(--text-sm);color:var(--text-muted)}
.rs-summary .ok{color:var(--green-600)}.rs-summary .bad{color:var(--red-600)}
.rs-empty{border:1px dashed var(--border-color);border-radius:8px;padding:16px;color:var(--text-muted);font-size:var(--text-sm)}
.rs-step{border:1px solid var(--border-color);border-radius:8px;margin-bottom:6px;background:var(--card-bg)}
.rs-step.viewing{border-color:var(--primary);box-shadow:0 0 0 1px var(--primary)}
.rs-step.failed{border-color:var(--red-300)}
.rs-head{display:flex;gap:8px;align-items:flex-start;padding:6px 8px;cursor:pointer}
.rs-icon{width:20px;height:20px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:600;background:var(--bg-gray);color:var(--text-muted)}
.rs-icon.ok{background:var(--bg-green);color:var(--green-700)}.rs-icon.bad{background:var(--bg-red);color:var(--red-700)}
.rs-what{flex:1;min-width:0}
.rs-title{font-weight:600;font-size:var(--text-sm)}
.rs-sub{color:var(--text-muted);font-size:var(--text-xs)}
.rs-msg{font-size:var(--text-sm);white-space:pre-line;margin-top:2px}
.rs-msg.ok{color:var(--green-700)}.rs-msg.bad{color:var(--red-600)}
.rs-tools{display:flex;gap:2px;flex:none}
.rs-tools .btn{padding:0 6px}
.rs-details{border-top:1px dashed var(--border-color);padding:6px 10px 8px 36px;font-size:var(--text-sm)}
.rs-details .rs-raw{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}
.rs-details .rs-raw .form-control{height:28px;padding:2px 8px;font-size:var(--text-sm);width:auto}
.rs-meta{color:var(--text-muted);margin-top:2px}
.rs-tag{display:inline-block;border-radius:6px;padding:0 6px;margin:2px 4px 0 0;background:var(--bg-gray)}
.rs-hook{background:var(--bg-purple)}.rs-hook.err{background:var(--bg-red)}
.rs-doc{background:var(--bg-blue)}
.rs-posts{margin-bottom:10px}
.rs-lane{display:flex;gap:8px;align-items:flex-start;margin-bottom:6px}
.rs-lane-name{flex:none;width:110px;padding-top:6px;font-size:var(--text-xs);font-weight:600;color:var(--text-muted)}
.rs-lane-posts{display:flex;gap:4px;flex-wrap:wrap;align-items:center;flex:1;min-width:0}
.rs-lane-step{display:inline-flex;gap:4px;align-items:center}
.rs-lane-posts .rs-arrow{color:var(--text-light);font-size:var(--text-xs)}
.rs-post{border:1px solid var(--border-color);border-radius:8px;background:var(--card-bg);padding:3px 8px;text-align:left;line-height:1.25;cursor:pointer;max-width:220px}
.rs-post:hover{border-color:var(--gray-500)}
.rs-post b{display:block;font-size:var(--text-xs);font-weight:600}
.rs-post span{display:block;font-size:11px;color:var(--text-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rs-post.active{border-color:var(--gray-900);box-shadow:0 0 0 1px var(--gray-900);background:var(--gray-100)}
.rs-post.off{opacity:.5;border-style:dashed}
.rs-other{display:flex;gap:8px;align-items:center;margin-top:4px}
.rs-other select{width:auto;max-width:260px}
.rs-tablet{border:1px solid var(--border-color);border-radius:12px;padding:12px;background:var(--bg-light-gray);position:relative}
.rs-tablet.busy:after{content:"";position:absolute;inset:0;background:rgba(255,255,255,.5);border-radius:12px}
.rs-banner{background:var(--bg-yellow);border-radius:8px;padding:6px 10px;margin-bottom:8px;font-size:var(--text-sm);display:flex;justify-content:space-between;align-items:center;gap:8px}
.rs-card{background:var(--card-bg);border:1px solid var(--border-color);border-radius:8px;padding:8px 10px;margin-bottom:8px}
.rs-card h6{margin:0 0 6px;font-size:var(--text-sm);color:var(--text-muted);font-weight:600}
.rs-state{font-size:var(--text-lg);font-weight:600}
.rs-cmds{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:6px}
.rs-cmds .btn{white-space:normal;min-height:34px}
.rs-cmds .btn-problem{background:var(--card-bg);color:var(--red-600);border:1px solid var(--red-300)}
.rs-cmds .btn-problem:hover{background:var(--bg-red)}
.rs-service{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px;padding-top:6px;border-top:1px dashed var(--border-color)}
.rs-service .btn{padding:0;font-size:var(--text-xs);color:var(--text-muted)}
.rs-row{display:grid;grid-template-columns:90px minmax(0,1fr);gap:8px;align-items:center;padding:5px 0;border-top:1px solid var(--border-color)}
.rs-row:first-of-type{border-top:0}
.rs-row>span{font-size:var(--text-xs);color:var(--text-muted)}
.rs-steps{margin:6px 0;padding-left:20px;font-size:var(--text-sm)}
.rs-steps .done{color:var(--text-muted);text-decoration:line-through}
.rs-steps .now{font-weight:600}
.rs-pick{display:flex;flex-direction:column;gap:4px}
.rs-pick label{display:flex;gap:8px;align-items:flex-start;margin:0;font-weight:normal;cursor:pointer;font-size:var(--text-sm)}
.rs-pick .rs-sub{margin-left:4px}
.rs-card summary{cursor:pointer;font-size:var(--text-sm)}
.rs-card details[open] summary{margin-bottom:6px}
.rs-card summary h6{display:inline;margin:0}
.rs-card details[open] .rs-short{display:none}
.rs-short{margin-left:8px}
.rs-chips{display:flex;gap:4px;flex-wrap:wrap}
.rs-chips .btn{padding:1px 8px}
.rs-field{display:grid;grid-template-columns:160px minmax(0,1fr);gap:8px;align-items:center;margin-bottom:4px;font-size:var(--text-sm)}
.rs-field .frappe-control{margin:0}
.rs-field .form-group{margin:0}
.rs-scan{display:flex;gap:6px}
.rs-scan input{flex:1}
.rs-otdr{display:flex;gap:6px}
.rs-otdr input{width:110px}
`;

const sim_state = (frm) => frm.__sim;

const sim_labels = (sim) =>
	Object.fromEntries([
		...sim.palette.workstations.map((w) => [w.code, w.label]),
		...sim.palette.parts.flatMap((p) => p.codes.map((code) => [code, p.item_code])),
		...sim.palette.commands.map((c) => [c.code, c.label]),
	]);

const sim_field_label = (sim, key) =>
	sim.palette.fields.find((f) => f.key === key)?.label || (key || "").replace(/^reading:/, "");

const sim_title = (sim, step) => {
	const label = sim_labels(sim)[step.code];
	const command = sim.palette.commands.some((c) => c.code === step.code);
	return {
		Scan:
			step.code === SIM_UNIT
				? __("Scan the unit")
				: command
				? __("Press «{0}»", [label])
				: label
				? __("Scan {0}: {1}", [label, step.code])
				: __("Scan {0}", [step.code]),
		Field: __("Set «{0}»: {1}", [
			sim_field_label(sim, step.field_key),
			step.value || __("by queue / empty"),
		]),
		OTDR: __("OTDR measurement: {0} dB", [step.value || "—"]),
		"New Unit": __("New unit without a label"),
		Tick: (String(step.value) === "0" ? __("Untick «{0}»") : __("Tick «{0}»")).replace(
			"{0}",
			step.note || step.code
		),
		Printer: step.value
			? __("Print labels {0} on «{1}»", [step.field_key, step.value])
			: __("Print labels {0} on the printer of the workplace", [step.field_key]),
	}[step.action];
};

const sim_new_step = (sim, action, extra = {}) => ({
	action,
	post: sim.post || "",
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
		`<optgroup label="${sim_esc(__("Posts"))}">`,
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

const sim_input = (key, value, placeholder) =>
	`<input class="form-control" data-k="${key}" value="${sim_esc(value)}" placeholder="${sim_esc(
		placeholder
	)}" ${key === "code" ? 'list="rs-codes"' : ""}>`;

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
		Tick: [sim_input("code", step.code, __("Checklist step")), sim_input("value", step.value, "1 / 0")],
		Printer: [
			sim_input("field_key", step.field_key, __("Label Size")),
			sim_input("value", step.value, __("Printer; empty: the own one")),
		],
	}[step.action]);

const sim_hook_html = (hook) =>
	`<span class="rs-tag rs-hook ${hook.error ? "err" : ""}" title="${sim_esc(
		JSON.stringify(hook.error || hook.result || {})
	)}">${sim_esc(hook.hook)} · ${sim_esc(__(hook.event))}${
		hook.error ? ` · ${sim_esc(hook.error)}` : ""
	}</span>`;

const sim_doc_html = (doc) =>
	`<div><span class="rs-tag rs-doc">${sim_esc(__(doc.doctype))} ${sim_esc(doc.name)}</span> ${sim_esc(
		doc.purpose ? __(doc.purpose) : ""
	)} ${doc.items
		.map(
			(i) =>
				`${sim_esc(i.item_code)} × ${sim_num(i.qty)}${i.batch_no ? ` (${sim_esc(i.batch_no)})` : ""}${
					i.from || i.to ? `: ${sim_esc(i.from || "—")} → ${sim_esc(i.to || "—")}` : ""
				}`
		)
		.join("; ")}</div>`;

const sim_unit_line = (unit) =>
	unit
		? `${sim_esc(unit.name)} · ${sim_esc(__(unit.status, null, "Production Unit"))}${
				unit.current_operation ? ` · ${sim_esc(unit.current_operation)}` : ""
		  }${unit.serial_no ? ` · ${sim_esc(unit.serial_no)}` : ""}`
		: "";

const sim_unit_html = (unit) =>
	unit
		? `<div class="rs-meta">${sim_unit_line(unit)}${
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

const sim_details_html = (sim, step, result) => `
	<div class="rs-details">
		${result?.hooks?.length ? `<div>${result.hooks.map(sim_hook_html).join("")}</div>` : ""}
		${result ? sim_unit_html(result.unit) : ""}
		${result ? result.documents.map(sim_doc_html).join("") : ""}
		<div class="rs-raw">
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
		</div>
		<button class="btn btn-xs btn-default" data-view>${sim_esc(__("Show the tablet after this step"))}</button>
	</div>`;

const sim_step_html = (sim, step, i) => {
	const result = sim.results[i];
	const state = !result ? "" : result.success ? "ok" : "bad";
	const message = !result
		? ""
		: result.success
		? result.message || __("Done")
		: result.error || __("Failed");
	return `
	<div class="rs-step ${sim.view === i ? "viewing" : ""} ${state === "bad" ? "failed" : ""}" data-i="${i}">
		<div class="rs-head" data-toggle-step>
			<span class="rs-icon ${state}">${state === "ok" ? "✓" : state === "bad" ? "✕" : i + 1}</span>
			<div class="rs-what">
				<div class="rs-title">${sim_esc(sim_title(sim, step))}</div>
				<div class="rs-sub">${i + 1} · ${sim_esc(step.action === "New Unit" ? __("system") : step.post)}${
		step.note && step.action !== "Tick" ? ` · ${sim_esc(step.note)}` : ""
	}</div>
				${message ? `<div class="rs-msg ${state}">${sim_esc(message)}</div>` : ""}
				${
					result?.documents?.length
						? `<div>${result.documents
								.map(
									(d) =>
										`<span class="rs-tag rs-doc">${sim_esc(__(d.doctype))} ${sim_esc(
											d.name
										)}</span>`
								)
								.join("")}</div>`
						: ""
				}
			</div>
			<span class="rs-tools">
				<button class="btn btn-xs btn-default" data-move="-1" title="${sim_esc(__("Up"))}">↑</button>
				<button class="btn btn-xs btn-default" data-move="1" title="${sim_esc(__("Down"))}">↓</button>
				<button class="btn btn-xs btn-default" data-drop title="${sim_esc(__("Remove"))}">×</button>
			</span>
		</div>
		${sim.open.has(i) ? sim_details_html(sim, step, result) : ""}
	</div>`;
};

const sim_summary_html = (sim) => {
	const ok = sim.results.filter((r) => r.success).length;
	const bad = sim.results.length - ok;
	const first = sim.results.findIndex((r) => !r.success);
	return `<div class="rs-summary">
		<span>${sim_esc(__("{0} steps", [sim.steps.length]))}</span>
		${sim.results.length ? `<span class="ok">✓ ${ok}</span>` : ""}
		${bad ? `<span class="bad">✕ ${bad}</span>` : ""}
		${first >= 0 ? `<a data-goto="${first}">${sim_esc(__("First failure: step {0}", [first + 1]))}</a>` : ""}
	</div>`;
};

const sim_steps_col_html = (sim) => `
	${sim_summary_html(sim)}
	${
		sim.steps.length
			? sim.steps.map((step, i) => sim_step_html(sim, step, i)).join("")
			: `<div class="rs-empty">${sim_esc(
					__(
						"Press buttons on the tablet on the right as an operator would. Every press becomes a step and runs at once on live data; everything is rolled back afterwards."
					)
			  )}</div>`
	}`;

const sim_hidden = (session) =>
	new Set([
		...(session.hidden_commands || []),
		...(session.warehouse_count?.hidden_commands || []),
		...(session.hidden_fields || []),
		...(session.warehouse_count?.hidden_fields || []),
	]);

const sim_fold_card = (sim, key, title, summary, body, { folded = false, attrs = "" } = {}) => `
	<div class="rs-card" ${attrs}><details ${sim.folded[key] ?? folded ? "" : "open"}>
		<summary data-fold="${key}"><h6>${sim_esc(title)}</h6><span class="rs-short">${sim_esc(
	summary
)}</span></summary>${body}</details></div>`;

const sim_next_line = (s) => {
	const step = s.next_step;
	if (!step) return s.state_label || __("Waiting for a unit");
	return (step.steps || []).find((row) => !row.done)?.text || (step.todo || [])[0] || step.title;
};

const sim_next_step = (s) => {
	const step = s.next_step;
	const line = (text) => `<div class="rs-sub">${sim_esc(text)}</div>`;
	if (!step) return `<div class="rs-state">${sim_esc(s.state_label || __("Waiting for a unit"))}</div>`;
	const steps = step.steps || [];
	const current = steps.findIndex((row) => !row.done);
	const listed = steps
		.map(
			(row, i) =>
				`<li class="${row.done ? "done" : i === current ? "now" : ""}">${sim_esc(row.text)}</li>`
		)
		.join("");
	const plain = (texts) => texts.filter(Boolean).map(line).join("");
	return `<div class="rs-state">${sim_esc(step.title)}</div>${plain([step.position])}${
		listed ? `<ol class="rs-steps">${listed}</ol>` : plain(step.todo)
	}${plain([step.then])}`;
};

const sim_picks_order = (s) =>
	Boolean(s.work_orders) && (s.context_fields || []).some((f) => f.key === "work_order" && f.editable_now);

const sim_header_card = (sim, s) => {
	const header = s.header || {};
	const here = (s.context_fields || []).find((f) => f.key === "unit")?.value;
	const unit = s.unit_card?.name === here ? s.unit_card : null;
	const title = [s.workplace_label || s.workplace || sim.post, s.script].filter(Boolean).join(" · ");
	const body = `${sim_next_step(s)}
		${
			header.work_order && !sim_picks_order(s)
				? `<div class="rs-sub">${sim_esc(
						[header.work_order, header.item_name, header.sales_order, header.customer]
							.filter(Boolean)
							.join(" · ")
				  )}</div>`
				: ""
		}
		${unit ? `<div class="rs-sub">${sim_unit_line(unit)}</div>` : ""}`;
	return sim_fold_card(sim, "next_step", title, sim_next_line(s), body);
};

const sim_orders_card = (sim, s, editable) => {
	if (!sim_picks_order(s)) return "";
	const orders = s.work_orders;
	const row = (value, title, sub, checked) => `
		<label>
			<input type="radio" name="rs-wo" data-order="${sim_esc(value)}" ${checked ? "checked" : ""} ${
		editable ? "" : "disabled"
	}>
			<span>${sim_esc(title)}<div class="rs-sub">${sim_esc(sub)}</div></span>
		</label>`;
	const started = (o) => o.progress || __("started {0} of {1}", [o.started, sim_num(o.qty)]);
	const order = (orders.queue || []).find((o) => o.name === orders.next);
	const title = order
		? `${order.name} · ${order.item_name || order.item_code}`
		: __("No Work Orders with room left");
	const how = [orders.auto ? __("by queue") : __("chosen by hand"), order && started(order)];
	const summary = [title, ...how].filter(Boolean).join(" · ");
	const body = `<div class="rs-pick">
		${row("", __("By queue"), __("Work Orders are taken in start order"), orders.auto)}
		${(orders.queue || [])
			.map((o) =>
				row(
					o.name,
					`${o.name} · ${o.item_name || o.item_code}`,
					[started(o), o.sales_order, o.customer].filter(Boolean).join(" · "),
					!orders.auto && orders.active === o.name
				)
			)
			.join("")}
	</div>`;
	return sim_fold_card(sim, "orders", orders.title || __("Work Order for the new unit"), summary, body, {
		folded: true,
	});
};

const SIM_MAIN = ["CMD-PU-DONE", "CMD-PU-BLANK-OK", "CMD-PU-COUNT"];
const SIM_PROBLEM = ["CMD-PU-REPAIR", "CMD-PU-BLANK-BAD"];
const sim_problem_buttons = (s) => (s.buttons || []).filter((b) => b.style === "Problem");
const SIM_OTHER = "__other";
const SIM_SERVICE = ["CMD-PU-CANCEL", "CMD-PU-COUNT-UNDO", "CMD-PU-END-SHIFT"];

const sim_commands_card = (sim, s, hidden, readonly) => {
	const checklist = s.checklist;
	const blocked = new Set(
		checklist && checklist.enforced && !checklist.complete ? checklist.blocks_commands || [] : []
	);
	const own_card = [s.repair?.command, ...sim_problem_buttons(s).map((b) => b.command)];
	const commands = (s.commands || []).filter(
		(c) => !hidden.has(c.command) && !own_card.includes(c.command)
	);
	if (!commands.length) return "";
	const button = (c, cls) =>
		`<button class="btn ${cls}" data-press="${sim_esc(c.command)}" ${
			readonly || blocked.has(c.command) ? "disabled" : ""
		} title="${
			blocked.has(c.command)
				? sim_esc(__("Tick every required checklist step first"))
				: sim_esc(c.command)
		}">${sim_esc(c.label)}</button>`;
	const main = commands.filter((c) => !SIM_PROBLEM.includes(c.command) && !SIM_SERVICE.includes(c.command));
	const problem = commands.filter((c) => SIM_PROBLEM.includes(c.command));
	const service = commands.filter((c) => SIM_SERVICE.includes(c.command));
	const ordered = [
		...main.filter((c) => SIM_MAIN.includes(c.command)),
		...main.filter((c) => !SIM_MAIN.includes(c.command)),
	];
	return `<div class="rs-card"><h6>${sim_esc(__("Actions"))}</h6>
		${
			ordered.length || problem.length
				? `<div class="rs-cmds">${[
						...ordered.map((c) =>
							button(c, `btn-sm ${blocked.has(c.command) ? "btn-default" : "btn-primary"}`)
						),
						...problem.map((c) => button(c, "btn-sm btn-problem")),
				  ].join("")}</div>`
				: ""
		}
		${
			service.length
				? `<div class="rs-service">${service.map((c) => button(c, "btn-link btn-xs")).join("")}</div>`
				: ""
		}
	</div>`;
};

const sim_materials_card = (sim, s) => {
	const materials = s.materials;
	if (!materials) return "";
	const scanned = materials.items.filter((m) => m.kind === "scan");
	const summary = [
		__("Items: {0}", [materials.items.length]),
		scanned.length &&
			__("scanned {0} of {1}", [
				scanned.filter((m) => flt(m.installed) >= flt(m.qty)).length,
				scanned.length,
			]),
	];
	const title = [__("What goes on at this stage"), materials.stage].filter(Boolean).join(" · ");
	const body = `${materials.items
		.map(
			(m) =>
				`<div class="rs-field"><span>${sim_esc(
					m.item_name || m.item_code
				)} <small class="text-muted">${sim_esc(m.item_code)}</small></span><span>× ${sim_esc(
					String(m.qty)
				)} ${sim_esc(m.uom || "")} · ${sim_esc(
					m.kind === "scan"
						? __("scan: {0} of {1}", [m.installed, m.qty])
						: m.kind === "blank"
						? __("blank from the marking branch")
						: __("written off by the norm")
				)}</span></div>`
		)
		.join("")}`;
	return sim_fold_card(sim, "materials", title, summary.filter(Boolean).join(" · "), body);
};

const sim_inspection_card = (s) => {
	const found = s.inspection;
	if (!found) return "";
	const rule = found.every > 1 ? __("every {0}th unit", [found.every]) : __("every unit");
	return `<div class="rs-card"><h6>${sim_esc(__("Inspection"))}</h6><div class="${
		found.required ? "text-warning" : "text-muted"
	}">${sim_esc(
		found.required
			? __("This unit needs a measurement ({0})", [rule])
			: __("This unit goes without a measurement ({0})", [rule])
	)}</div></div>`;
};

const sim_checklist_card = (sim, s, readonly) => {
	const checklist = s.checklist;
	if (!checklist) return "";
	const required = checklist.steps.filter((x) => x.required);
	const title = [__("Checklist"), checklist.stage].filter(Boolean).join(" · ");
	const ticked = __("Ticked {0} of {1} required", [required.filter((x) => x.done).length, required.length]);
	const body = `${
		checklist.instruction ? `<div class="rs-sub">${sim_esc(sim_text(checklist.instruction))}</div>` : ""
	}
		${
			checklist.file
				? `<div><a href="${sim_esc(
						checklist.file.url
				  )}" target="_blank" rel="noopener"><i class="fa fa-file-pdf-o"></i> ${sim_esc(
						__("Open the instruction")
				  )}</a></div>`
				: ""
		}
		<div class="rs-sub">${sim_esc(ticked)}</div>
		<div class="rs-pick">${checklist.steps
			.map(
				(x) => `<label><input type="checkbox" data-tick="${sim_esc(x.id)}" data-text="${sim_esc(
					x.text
				)}" ${x.done ? "checked" : ""} ${readonly ? "disabled" : ""}>
				<span>${sim_esc(x.text)}${x.required ? "" : ` <span class="rs-sub">${sim_esc(__("optional"))}</span>`}${
					x.by ? `<div class="rs-sub">${sim_esc(__("ticked by {0}", [x.by]))}</div>` : ""
				}</span></label>`
			)
			.join("")}</div>`;
	return sim_fold_card(sim, "checklist", title, ticked, body);
};

const sim_defect_card = (sim, s, readonly) => {
	const { repair } = s;
	const problems = sim_problem_buttons(s);
	if (!repair && !problems.length) return "";
	const off = readonly ? "disabled" : "";
	const label = repair && (s.commands || []).find((c) => c.command === repair.command)?.label;
	const summary = [label, ...problems.map((b) => b.name)].filter(Boolean).join(" · ");
	const body = `${
		repair ? sim_repair_choices(s, repair, off) : ""
	}<div class="rs-cmds" style="margin-top:6px">${problems
		.map(
			(b) =>
				`<button class="btn btn-sm btn-default" data-press="${sim_esc(b.command)}" ${off}>${sim_esc(
					b.name
				)}</button>`
		)
		.join("")}</div>${sim_written_off(s)}`;
	return sim_fold_card(sim, "defect", __("Defect"), summary, body, { attrs: "data-defect" });
};

const sim_repair_choices = (s, repair, off) => {
	const label = (s.commands || []).find((c) => c.command === repair.command)?.label || repair.command;
	return `<div data-repair="${sim_esc(repair.command)}">
		<select class="form-control input-sm" data-repair-reason ${off}>
			<option value="">${sim_esc(__("Choose the defect"))}</option>
			${repair.reasons.map((r) => `<option value="${sim_esc(r)}">${sim_esc(r)}</option>`).join("")}
			<option value="${SIM_OTHER}">${sim_esc(__("Other defect"))}</option>
		</select>
		<input class="form-control input-sm" style="display:none;margin-top:6px" data-repair-comment ${off}>
		<button class="btn btn-sm btn-problem" style="margin-top:6px" data-repair-go disabled>${sim_esc(
			label
		)}</button>
	</div>`;
};

const sim_repair_choice = (card) => {
	const reason = card.find("[data-repair-reason]").val();
	const comment = card.find("[data-repair-comment]").val().trim();
	return { reason, comment, ready: reason === SIM_OTHER ? !!comment : !!reason };
};

const sim_repair_sync = (card) => {
	const { reason, ready } = sim_repair_choice(card);
	card.find("[data-repair-comment]")
		.toggle(!!reason)
		.attr("placeholder", reason === SIM_OTHER ? __("Describe the defect") : __("Comment (optional)"));
	card.find("[data-repair-go]").prop("disabled", !ready);
};

const sim_written_off = (found) =>
	(found.written_off || []).length
		? `<div class="rs-sub">${sim_esc(__("Already written off"))}: ${found.written_off
				.map((w) => sim_esc(`${w.item_code} × ${sim_num(w.qty)}`))
				.join(", ")}</div>`
		: "";

const sim_part_card = (s, readonly) => {
	const asked = s.button_part;
	if (!asked) return "";
	return `<div class="rs-card"><h6>${sim_esc(asked.title)}</h6>
		<div class="rs-sub">${sim_esc(asked.prompt)}</div>
		<div class="rs-chips">${(asked.items || [])
			.map(
				(i) =>
					`<button class="btn btn-xs btn-default" data-scan="${sim_esc(i.item_code)}" ${
						readonly || i.scan ? "disabled" : ""
					}>${sim_esc(i.item_name || i.item_code)}</button>`
			)
			.join("")}</div>
		${sim_written_off(asked)}</div>`;
};

const sim_printer_choices = (choices, readonly) => {
	const off = readonly ? "disabled" : "";
	if (choices.suitable.length)
		return `<div class="rs-chips">${choices.suitable
			.map(
				(p) =>
					`<button class="btn btn-xs btn-default" data-printer="${sim_esc(
						p.printer
					)}" data-size="${sim_esc(choices.label_size)}" ${off}>${sim_esc(
						[p.printer, p.place].filter(Boolean).join(" · ")
					)}</button>`
			)
			.join("")}</div>`;
	return `<div class="rs-sub">${sim_esc(
		__("No other printer has the roll {0}. Change the roll and mark it in the system:", [
			choices.label_size,
		])
	)}</div>${choices.others
		.map((p) => `<div class="rs-sub">${sim_esc([p.problem, p.place].filter(Boolean).join(" · "))}</div>`)
		.join("")}`;
};

const sim_printer_row = (sim, p, readonly) => {
	const off = readonly ? "disabled" : "";
	const choices = sim.printers?.post === sim.post && sim.printers.label_size === p.label_size;
	const place = [p.printer, p.place].filter(Boolean).join(" · ");
	return `${p.substitute ? `<div><b>${sim_esc(__("Labels are printed on: {0}", [place]))}</b></div>` : ""}
		${p.problem ? `<div class="text-danger">${sim_esc(p.problem)}</div>` : ""}
		<div class="rs-chips mt-1">
		${
			p.substitute
				? `<button class="btn btn-xs btn-default" data-printer="" data-size="${sim_esc(
						p.label_size
				  )}" ${off || (p.own_ready ? "" : "disabled")}>${sim_esc(
						__("Back to own printer: {0}", [p.own || "—"])
				  )}</button>`
				: ""
		}
		${
			p.can_choose
				? `<button class="btn btn-xs btn-default" data-printers-of="${sim_esc(
						p.label_size
				  )}" ${off}>${sim_esc(__("Print on another printer"))}</button>`
				: ""
		}</div>
		${choices ? sim_printer_choices(sim.printers, readonly) : ""}`;
};

const sim_printing_card = (sim, s, readonly) => {
	const printing = s.printing;
	if (!printing) return "";
	const broken = printing.printers.find((p) => p.problem);
	const waiting = printing.waiting.map((w) => w.name);
	const summary = broken
		? broken.problem
		: waiting.length
		? __("Scan the printed label: {0}", [waiting.join(", ")])
		: __("Labels are printed on: {0}", [printing.printers.map((p) => p.printer).join(", ")]);
	const body = `${printing.printers
		.map((p) => sim_printer_row(sim, p, readonly))
		.join("")}${printing.waiting
		.map(
			(w) =>
				`<div class="rs-chips mt-1"><button class="btn btn-xs btn-primary" data-scan="${sim_esc(
					w.name
				)}" ${readonly ? "disabled" : ""}>${sim_esc(
					__("Scan the printed label: {0}", [w.name])
				)}</button></div>`
		)
		.join("")}`;
	return sim_fold_card(sim, "printing", __("Label printing"), summary, body);
};

const sim_blank_card = (sim, s, readonly) => {
	const blank = s.blank;
	const items = (blank?.items || []).map((i) => (typeof i === "string" ? { item_code: i } : i));
	if (!items.length) return "";
	return `<div class="rs-card"><h6>${sim_esc(__("What we mark"))}</h6><div class="rs-chips">${items
		.map(
			(i) =>
				`<button class="btn btn-xs ${
					i.item_code === blank.chosen ? "btn-primary" : "btn-default"
				}" data-field="base_item" data-value="${sim_esc(i.item_code)}" ${
					readonly ? "disabled" : ""
				}>${sim_esc(i.item_name || i.item_code)}</button>`
		)
		.join("")}</div></div>`;
};

const sim_count_card = (sim, s) => {
	const wc = s.warehouse_count;
	if (!wc) return "";
	const title = [__("List"), wc.flow].filter(Boolean).join(" · ");
	const summary = (wc.totals || []).length ? wc.totals.join(" · ") : wc.count || "";
	const body = `
		<div class="rs-sub">${sim_esc([wc.mode, wc.count, wc.source].filter(Boolean).join(" · "))}</div>
		${(wc.totals || []).map((t) => `<div><b>${sim_esc(t)}</b></div>`).join("")}
		${(wc.lines || [])
			.slice(0, 8)
			.map(
				(l) =>
					`<div class="rs-sub">${sim_esc(
						[
							l.item_name || l.item_code,
							l.code,
							`× ${sim_num(l.qty)}`,
							l.reject ? __("reject") : "",
							l.reason,
						]
							.filter(Boolean)
							.join(" · ")
					)}</div>`
			)
			.join("")}`;
	return sim_fold_card(sim, "count", title, summary, body);
};

const sim_fields_card = (sim, s, hidden) => {
	const state = s.state || "idle";
	const live = (f) =>
		f.app_editable &&
		f.editable_now &&
		(!(f.editable_in_states || []).length || f.editable_in_states.includes(state));
	const fields = (s.context_fields || []).filter(
		(f) =>
			!hidden.has(f.key) &&
			!f.undeclared &&
			(f.show_in_app || f.app_editable) &&
			!["work_order", "unit"].includes(f.key) &&
			!(f.key === "base_item" && s.blank) &&
			(live(f) || (f.value != null && f.value !== ""))
	);
	if (!fields.length) return "";
	const summary = fields.map((f) => `${f.label}: ${f.display || f.value || "—"}`).join(" · ");
	const body = `${fields
		.map(
			(f) =>
				`<div class="rs-field"><span>${sim_esc(f.label)}</span>${
					live(f) && !sim.view_mode
						? `<div data-control="${sim_esc(f.key)}"></div>`
						: `<span>${sim_esc(f.display || f.value || "—")}</span>`
				}</div>`
		)
		.join("")}`;
	return sim_fold_card(sim, "fields", __("Fields"), summary, body);
};

const sim_units_select = (sim) =>
	(sim.palette.units || []).length
		? `<select class="form-control input-xs" data-take-unit style="width:auto;display:inline-block;height:24px;padding:0 6px">
			<option value="">${sim_esc(__("Take a unit in work…"))}</option>
			${sim.palette.units
				.map(
					(u, i) =>
						`<option value="${i}" ${u.post ? "" : "disabled"}>${sim_esc(
							`${u.unit} · ${u.stage} · ${u.started ? __("in work") : __("Unit is due here")}`
						)}</option>`
				)
				.join("")}
		</select>`
		: "";

const sim_scan_card = (sim, readonly) => {
	if (readonly) return "";
	const route = sim.palette.kind === "route";
	const post = sim.palette.posts.find((p) => p.post === sim.post) || {};
	const stages = (post.stages || []).map((x) => parseInt(x));
	const parts = sim.palette.parts.filter((p) => !route || stages.includes(p.stage_no));
	const chip = (code, label) =>
		`<button class="btn btn-xs btn-default" data-scan="${sim_esc(code)}" title="${sim_esc(
			code
		)}">${sim_esc(label)}</button>`;
	const row = (label, body) =>
		body
			? `<div class="rs-row"><span>${sim_esc(label)}</span><div class="rs-chips">${body}</div></div>`
			: "";
	const body = `
		<div class="rs-scan" style="margin-bottom:6px">
			<input class="form-control input-sm" data-scan-input list="rs-codes" placeholder="${sim_esc(
				__("Any code: unit, part, batch, command")
			)}">
			<button class="btn btn-sm btn-default" data-scan-go>${sim_esc(__("Scan"))}</button>
		</div>
		${
			route
				? row(
						__("Simulator unit row"),
						`<button class="btn btn-xs btn-secondary" data-new-unit>${sim_esc(
							__("New unit")
						)}</button>${chip(SIM_UNIT, __("Last unit"))}${sim_units_select(sim)}`
				  )
				: row(__("Items"), (sim.palette.items || []).map((code) => chip(code, code)).join(""))
		}
		${row(
			__("Parts"),
			parts.flatMap((p) => p.codes.map((code) => chip(code, `${p.item_code}: ${code}`))).join("")
		)}
		${
			route && post.workstation
				? row(
						__("Simulator workstation row"),
						sim.palette.workstations.map((w) => chip(w.code, w.label)).join("")
				  )
				: ""
		}
		${
			route && post.device
				? `<div class="rs-row"><span>${sim_esc(
						__("Simulator device row")
				  )}</span><div class="rs-otdr">
			<input class="form-control input-sm" data-otdr="value" placeholder="${sim_esc(__("Loss, dB"))}">
			<input class="form-control input-sm" data-otdr="distance" placeholder="${sim_esc(__("Distance, km"))}">
			<button class="btn btn-sm btn-default" data-otdr-go>${sim_esc(__("OTDR measurement"))}</button>
		</div></div>`
				: ""
		}`;
	return sim_fold_card(sim, "scanner", __("Scanner"), "", body);
};

const sim_tablet_html = (sim) => {
	const s = sim.tablet;
	const readonly = sim.view != null;
	const banner = readonly
		? `<div class="rs-banner"><span>${sim_esc(
				__("Tablet state after step {0}. Buttons are off.", [sim.view + 1])
		  )}</span><button class="btn btn-xs btn-default" data-live>${sim_esc(
				__("Back to the last step")
		  )}</button></div>`
		: "";
	if (!s)
		return `<div class="rs-tablet">${banner}<div class="rs-empty">${sim_esc(__("Loading…"))}</div></div>`;
	if (s.error)
		return `<div class="rs-tablet">${banner}<div class="rs-card text-danger">${sim_esc(
			s.error
		)}</div></div>`;
	const hidden = sim_hidden(s);
	const editable = !readonly;
	return `<div class="rs-tablet ${sim.busy ? "busy" : ""}">
		${banner}
		${sim_header_card(sim, s)}
		${sim_orders_card(sim, s, editable)}
		${sim_printing_card(sim, s, readonly)}
		${sim_blank_card(sim, s, readonly)}
		${sim_inspection_card(s)}
		${sim_materials_card(sim, s)}
		${sim_checklist_card(sim, s, readonly)}
		${sim_commands_card(sim, s, hidden, readonly)}
		${sim_defect_card(sim, s, readonly)}
		${sim_part_card(s, readonly)}
		${sim_count_card(sim, s)}
		${sim_fields_card({ ...sim, view_mode: readonly }, s, hidden)}
		${sim_scan_card(sim, readonly)}
	</div>`;
};

const sim_post_button = (sim, p) =>
	`<button class="rs-post ${p.post === sim.post ? "active" : ""} ${
		p.disabled ? "off" : ""
	}" data-post="${sim_esc(p.post)}" title="${sim_esc(
		[p.post, ...(p.stages || []), p.disabled ? __("disabled") : ""].filter(Boolean).join("\n")
	)}">
		<b>${sim_esc(sim.palette.kind === "route" ? p.stages[0] : p.post)}${
		sim.palette.kind === "route" && p.stages.length > 1 ? ` +${p.stages.length - 1}` : ""
	}</b>
		<span>${sim_esc(sim.palette.kind === "route" ? p.post : p.stages.join(", "))}${
		p.disabled ? ` · ${sim_esc(__("disabled"))}` : ""
	}</span>
	</button>`;

const sim_posts_html = (sim) => {
	const posts = sim.palette.posts;
	const lanes = [...new Set(["", ...posts.map((p) => p.branch || "")])]
		.map((branch) => ({ branch, posts: posts.filter((p) => (p.branch || "") === branch) }))
		.filter((lane) => lane.posts.length)
		.sort((a, b) => (a.posts[0].first_stage || 0) - (b.posts[0].first_stage || 0));
	const others = sim.palette.workplaces.filter((w) => !posts.some((p) => p.post === w));
	const route = sim.palette.kind === "route";
	return `<div class="rs-posts">
		${lanes
			.map(
				(lane) => `<div class="rs-lane">
			<div class="rs-lane-name">${sim_esc(route ? lane.branch || __("Main line") : __("Posts"))}</div>
			<div class="rs-lane-posts">${lane.posts
				.map(
					(p, i) =>
						`<span class="rs-lane-step">${
							i ? `<span class="rs-arrow">→</span>` : ""
						}${sim_post_button(sim, p)}</span>`
				)
				.join("")}</div>
		</div>`
			)
			.join("")}
		${
			others.length
				? `<div class="rs-other"><div class="rs-lane-name" style="padding:0">${sim_esc(
						__("Other")
				  )}</div>
			<select class="form-control input-xs" data-post-other>
				<option value="">${sim_esc(__("Other workplace…"))}</option>
				${others
					.map(
						(w) =>
							`<option value="${sim_esc(w)}" ${w === sim.post ? "selected" : ""}>${sim_esc(
								w
							)}</option>`
					)
					.join("")}
			</select></div>`
				: ""
		}
	</div>`;
};

const sim_controls = (frm) => {
	const sim = sim_state(frm);
	const s = sim.tablet;
	if (!s || s.error || sim.view != null) return;
	const wrapper = sim.dialog.fields_dict.body.$wrapper;
	wrapper.find("[data-control]").each((_i, el) => {
		const key = el.dataset.control;
		const f = (s.context_fields || []).find((x) => x.key === key);
		if (!f) return;
		const df =
			f.fieldtype === "Select"
				? { fieldtype: "Select", options: ["", ...(f.options || "").split("\n")].join("\n") }
				: f.fieldtype === "Link" && f.link_doctype
				? { fieldtype: "Link", options: f.link_doctype }
				: { fieldtype: ["Float", "Int"].includes(f.fieldtype) ? f.fieldtype : "Data" };
		const control = frappe.ui.form.make_control({
			parent: el,
			df: {
				...df,
				fieldname: `rs_${key}`,
				label: "",
				placeholder: f.label,
				onchange: () => {
					const value = control.get_value();
					if ((value ?? "") === (f.value ?? "")) return;
					sim_add(frm, [sim_new_step(sim, "Field", { field_key: key, value: value ?? "" })]);
				},
			},
			render_input: true,
			only_input: true,
		});
		control.set_value(f.value || "");
	});
};

const sim_render = (frm) => {
	const sim = sim_state(frm);
	const body = sim.dialog.fields_dict.body.$wrapper;
	const left = body.find(".rs-col.left").scrollTop() || 0;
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
						(x) =>
							`<option value="${sim_esc(x.name)}" ${
								x.name === sim.scenario ? "selected" : ""
							}>${sim_esc(x.scenario_name)}</option>`
					)
					.join("")}
			</select>
			<input class="form-control" data-bar="employee" list="rs-employees" value="${sim_esc(
				sim.employee
			)}" placeholder="${sim_esc(__("Employee"))}">
			<datalist id="rs-employees">${sim.employees
				.map((e) => `<option value="${sim_esc(e.name)}">${sim_esc(e.employee_name)}</option>`)
				.join("")}</datalist>
			<button class="btn btn-sm btn-default" data-bar="save">${sim_esc(__("Save"))}</button>
			<button class="btn btn-sm btn-default" data-bar="save_as">${sim_esc(__("Save as New"))}</button>
			<button class="btn btn-sm btn-default" data-bar="clear">${sim_esc(__("Start over"))}</button>
			<span class="text-muted small">${sim_esc(
				__("Every press replays all steps on live data and rolls everything back")
			)}</span>
		</div>
		<div class="rs-main">
			<div class="rs-col left">${sim_steps_col_html(sim)}</div>
			<div class="rs-col">${sim_posts_html(sim)}${sim_tablet_html(sim)}</div>
		</div>
	`);
	body.find(".rs-col.left").scrollTop(left);
	sim_controls(frm);
};

const sim_set = (frm, changes) => {
	Object.assign(sim_state(frm), changes);
	sim_render(frm);
};

const sim_steps_payload = (steps) =>
	steps.map((step, i) => ({ ...step, idx: i + 1, distance: flt(step.distance) || null }));

const sim_play = (frm, changes = {}) => {
	const sim = sim_state(frm);
	Object.assign(sim, changes, { busy: true, view: null });
	sim_render(frm);
	return frappe
		.xcall(`${SIM_METHOD}.play`, {
			steps: JSON.stringify(sim_steps_payload(sim.steps)),
			employee: sim.employee || null,
			post: sim.post || null,
		})
		.then(({ results, tablet }) => sim_set(frm, { results, tablet, busy: false }))
		.catch(() => sim_set(frm, { busy: false }));
};

const sim_view_step = (frm, i) => {
	const sim = sim_state(frm);
	const step = sim.steps[i];
	const post = step.action === "New Unit" ? sim.post : step.post;
	sim_set(frm, { busy: true });
	return frappe
		.xcall(`${SIM_METHOD}.play`, {
			steps: JSON.stringify(sim_steps_payload(sim.steps.slice(0, i + 1))),
			employee: sim.employee || null,
			post,
		})
		.then(({ tablet }) => sim_set(frm, { tablet, view: i, busy: false }))
		.catch(() => sim_set(frm, { busy: false }));
};

const sim_add = (frm, steps) => {
	const sim = sim_state(frm);
	if (sim.busy) return;
	sim_play(frm, { steps: [...sim.steps, ...steps], scenario_dirty: true });
};

const sim_doc = (frm, sim, name) => ({
	doctype: "Flow Scenario",
	scenario_name: name,
	route: sim.palette.kind === "route" ? sim.context : null,
	warehouse_flow: sim.palette.kind === "flow" ? sim.context : null,
	employee: sim.employee || null,
	steps: sim_steps_payload(sim.steps).map(({ idx, ...row }) => ({ ...row, doctype: "Flow Scenario Step" })),
});

const sim_load_scenarios = (frm) => {
	const sim = sim_state(frm);
	return frappe.db
		.get_list("Flow Scenario", {
			filters: { [sim.palette.kind === "flow" ? "warehouse_flow" : "route"]: sim.context },
			fields: ["name", "scenario_name"],
			order_by: "modified desc",
			limit: 100,
		})
		.then((scenarios) => sim_set(frm, { scenarios }));
};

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
		? frappe.xcall("frappe.client.get", { doctype: "Flow Scenario", name }).then((doc) => {
				const steps = doc.steps.map(({ action, post, code, field_key, value, distance, note }) => ({
					action,
					post: post || "",
					code: code || "",
					field_key: field_key || "",
					value: value || "",
					distance: distance || "",
					note: note || "",
				}));
				const last = [...steps].reverse().find((x) => x.post)?.post;
				return sim_play(frm, {
					scenario: name,
					employee: doc.employee || sim_state(frm).employee,
					steps,
					results: [],
					open: new Set(),
					post: last || sim_state(frm).post,
				});
		  })
		: sim_play(frm, { scenario: null, steps: [], results: [], open: new Set() });

const sim_move = (list, from, to) =>
	to < 0 || to >= list.length
		? list
		: list.map((row, i) => (i === from ? list[to] : i === to ? list[from] : row));

const sim_bind = (frm) => {
	const wrapper = sim_state(frm).dialog.fields_dict.body.$wrapper;
	const index = (el) => parseInt($(el).closest(".rs-step").attr("data-i"));
	const sim = () => sim_state(frm);
	wrapper.on("change", ".rs-raw [data-k]", (e) => {
		const i = index(e.target);
		const steps = sim().steps.map((step, n) =>
			n === i ? { ...step, [e.target.dataset.k]: e.target.value } : step
		);
		sim_play(frm, { steps });
	});
	wrapper.on("click", "[data-toggle-step]", (e) => {
		if ($(e.target).closest(".rs-tools").length) return;
		const i = index(e.currentTarget);
		const open = new Set(sim().open);
		open.has(i) ? open.delete(i) : open.add(i);
		sim_set(frm, { open });
	});
	wrapper.on("click", "[data-fold]", (e) => {
		const { fold } = e.currentTarget.dataset;
		sim().folded[fold] = e.currentTarget.parentElement.open;
	});
	wrapper.on("click", "[data-view]", (e) => sim_view_step(frm, index(e.currentTarget)));
	wrapper.on("click", "[data-live]", () => sim_play(frm));
	wrapper.on("click", "[data-goto]", (e) => {
		const i = parseInt(e.currentTarget.dataset.goto);
		sim_set(frm, { open: new Set([...sim().open, i]) });
		wrapper.find(`.rs-step[data-i="${i}"]`)[0]?.scrollIntoView({ block: "center" });
	});
	wrapper.on("click", "[data-move]", (e) => {
		const i = index(e.currentTarget);
		sim_play(frm, {
			steps: sim_move(sim().steps, i, i + parseInt(e.currentTarget.dataset.move)),
			open: new Set(),
		});
	});
	wrapper.on("click", "[data-drop]", (e) => {
		const i = index(e.currentTarget);
		sim_play(frm, { steps: sim().steps.filter((_s, n) => n !== i), open: new Set() });
	});
	wrapper.on("click", "[data-post]", (e) => sim_play(frm, { post: e.currentTarget.dataset.post }));
	wrapper.on(
		"change",
		"[data-post-other]",
		(e) => e.target.value && sim_play(frm, { post: e.target.value })
	);
	wrapper.on("click", "[data-press]", (e) =>
		sim_add(frm, [sim_new_step(sim(), "Scan", { code: e.currentTarget.dataset.press })])
	);
	wrapper.on("click", "[data-scan]", (e) =>
		sim_add(frm, [sim_new_step(sim(), "Scan", { code: e.currentTarget.dataset.scan })])
	);
	wrapper.on("change input", "[data-repair-reason], [data-repair-comment]", (e) =>
		sim_repair_sync($(e.currentTarget).closest("[data-repair]"))
	);
	wrapper.on("click", "[data-repair-go]", (e) => {
		const card = $(e.currentTarget).closest("[data-repair]");
		const { reason, comment } = sim_repair_choice(card);
		sim_add(frm, [
			sim_new_step(sim(), "Field", {
				field_key: "repair_reason",
				value: reason === SIM_OTHER ? "" : reason,
			}),
			sim_new_step(sim(), "Field", { field_key: "repair_comment", value: comment }),
			sim_new_step(sim(), "Scan", { code: card.attr("data-repair") }),
		]);
	});
	wrapper.on("change", "[data-tick]", (e) =>
		sim_add(frm, [
			sim_new_step(sim(), "Tick", {
				code: e.target.dataset.tick,
				value: e.target.checked ? "1" : "0",
				note: e.target.dataset.text,
			}),
		])
	);
	wrapper.on("change", "[data-order]", (e) =>
		sim_add(frm, [
			sim_new_step(sim(), "Field", { field_key: "work_order", value: e.target.dataset.order }),
		])
	);
	wrapper.on("click", "[data-field]", (e) =>
		sim_add(frm, [
			sim_new_step(sim(), "Field", {
				field_key: e.currentTarget.dataset.field,
				value: e.currentTarget.dataset.value,
			}),
		])
	);
	wrapper.on("click", "[data-printers-of]", (e) =>
		frappe
			.xcall(`${PRINTING_METHOD}.workplace_choices`, {
				workplace: sim().post,
				label_size: e.currentTarget.dataset.printersOf,
			})
			.then((found) => sim_set(frm, { printers: { ...found, post: sim().post } }))
	);
	wrapper.on("click", "[data-printer]", (e) => {
		sim().printers = null;
		sim_add(frm, [
			sim_new_step(sim(), "Printer", {
				field_key: e.currentTarget.dataset.size,
				value: e.currentTarget.dataset.printer,
			}),
		]);
	});
	const scan_typed = () => {
		const code = wrapper.find("[data-scan-input]").val().trim();
		code && sim_add(frm, [sim_new_step(sim(), "Scan", { code })]);
	};
	wrapper.on("click", "[data-scan-go]", scan_typed);
	wrapper.on("keydown", "[data-scan-input]", (e) => {
		if (e.key === "Enter") scan_typed();
	});
	wrapper.on("change", "[data-take-unit]", (e) => {
		const unit = sim().palette.units[e.target.value];
		if (!unit || sim().busy) return;
		const step = { ...sim_new_step(sim(), "Scan", { code: unit.unit }), post: unit.post };
		sim_play(frm, { post: unit.post, steps: [...sim().steps, step], scenario_dirty: true });
	});
	wrapper.on("click", "[data-new-unit]", () =>
		sim_add(frm, [sim_new_step(sim(), "New Unit"), sim_new_step(sim(), "Scan", { code: SIM_UNIT })])
	);
	wrapper.on("click", "[data-otdr-go]", () =>
		sim_add(frm, [
			sim_new_step(sim(), "OTDR", {
				code: SIM_UNIT,
				value: wrapper.find("[data-otdr=value]").val(),
				distance: wrapper.find("[data-otdr=distance]").val(),
			}),
		])
	);
	wrapper.on("change", "[data-bar=scenario]", (e) => sim_open_scenario(frm, e.target.value));
	wrapper.on("change", "[data-bar=employee]", (e) => sim_play(frm, { employee: e.target.value }));
	wrapper.on("click", "[data-bar=save]", () => sim_save(frm));
	wrapper.on("click", "[data-bar=save_as]", () => sim_save_as(frm));
	wrapper.on("click", "[data-bar=clear]", () =>
		sim_play(frm, { steps: [], results: [], open: new Set(), scenario: null })
	);
};

const open_simulator = (frm, kind) =>
	Promise.all([
		frappe.xcall(
			`${SIM_METHOD}.palette`,
			kind === "flow" ? { flow: frm.doc.name } : { route: frm.doc.name }
		),
		frappe.db.get_list("Employee", {
			filters: { status: "Active" },
			fields: ["name", "employee_name"],
			limit: 500,
		}),
	]).then(([palette, employees]) => {
		const dialog = new frappe.ui.Dialog({
			title: __("Simulator: {0}", [palette.title]),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
		});
		dialog.$wrapper.find(".modal-dialog").css({ maxWidth: "96vw", width: "96vw" });
		frm.__sim = {
			dialog,
			palette,
			context: frm.doc.name,
			employees,
			employee: palette.employee || "",
			scenarios: [],
			scenario: null,
			steps: [],
			results: [],
			tablet: null,
			post: palette.posts[0]?.post || palette.workplaces[0] || "",
			view: null,
			open: new Set(),
			folded: {},
			busy: false,
		};
		sim_bind(frm);
		sim_render(frm);
		dialog.show();
		sim_load_scenarios(frm);
		sim_play(frm);
	});

frappe.ui.form.on("Process Route", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Simulator"), () => open_simulator(frm, "route"));
		frm.trigger("form_buttons_changed");
	},
});

frappe.ui.form.on("Warehouse Flow", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Simulator"), () => open_simulator(frm, "flow"));
	},
});
