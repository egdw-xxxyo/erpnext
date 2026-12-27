const ROUTE_METHOD = "erpnext.manufacturing.flow.routes";
const MAIN = "";
const TRACKS = ["Unit", "Blank", "Batch", "Quantity"];
const BOM_TRACKS = ["Unit", "Quantity"];
const EVENTS = [
	"Component",
	"Start",
	"Before Pass",
	"After Pass",
	"Measured",
	"Repair",
	"Button",
	"Blank Rejected",
];
const JOIN_GAP = 14;
const JOIN_ENTRY = 16;
const MIN_ZOOM = 0.2;
const MAX_ZOOM = 2;

const re_esc = (value) =>
	frappe.utils.escape_html(value === null || value === undefined ? "" : String(value));
const re_num = (value) => format_number(flt(value, 3), null, flt(value, 3) % 1 ? 1 : 0);
const re_name = (doctype, name) => __(name, null, doctype);

const route_action = (frm, method) =>
	frappe
		.call({ method: `${ROUTE_METHOD}.${method}`, args: { route: frm.doc.name }, freeze: true })
		.then(({ message }) =>
			message === frm.doc.name ? frm.reload_doc() : frappe.set_route("Form", "Process Route", message)
		);

const sorted = (rows) => [...(rows || [])].sort((a, b) => a.idx - b.idx);
const all_stages = (frm) => sorted(frm.doc.stages);
const stages_of = (frm, branch) => all_stages(frm).filter((s) => (s.branch || MAIN) === branch);
const branches = (frm) => sorted(frm.doc.branches);
const branch_row = (frm, name) => branches(frm).find((b) => b.branch_name === name);
const HOOK_ORDER = [
	"Start",
	"Component",
	"Measured",
	"Button",
	"Repair",
	"Before Pass",
	"After Pass",
	"Blank Rejected",
];
const hooks_of = (frm, operation) =>
	sorted(frm.doc.stage_hooks)
		.filter((h) => h.operation === operation)
		.sort((a, b) => HOOK_ORDER.indexOf(a.event) - HOOK_ORDER.indexOf(b.event) || a.idx - b.idx);
const PARTS_SHOWN = 3;
const branch_at = (frm, operation) => {
	const stage = all_stages(frm).find((s) => s.operation === operation);
	return stage ? stage.branch || MAIN : null;
};
const joining = (frm, target) => branches(frm).filter((b) => branch_at(frm, b.merge_operation) === target);
const stock_operation = (frm) =>
	(frm.doc.stage_hooks || []).find((h) => h.action === "enter_stock")?.operation || null;

const TIER = "tier:";
const is_tier = (name) => (name || "").startsWith(TIER);
const all_tiers = (rows) => (rows || []).flatMap((t) => [t, ...all_tiers(t.children)]);
const TIERS_OFF = "process_route_tiers_off";
const tiers_off = () => localStorage.getItem(TIERS_OFF) === "1";
const tier_rows = (frm) =>
	(!is_overview(frm) && context(frm).draft_tiers) || context(frm).summary?.tiers || [];
const top_tiers = (frm) => {
	if (tiers_off()) return [];
	const rows = tier_rows(frm);
	const bom = by_norms(frm) && frm.__route_norms?.bom;
	return bom ? rows.filter((t) => t.parent_boms.includes(bom)) : rows;
};
const tier_of = (frm, name) => all_tiers(top_tiers(frm)).find((t) => TIER + t.key === name);
const stage_key = (target, operation) =>
	is_tier(target) ? `${target.slice(TIER.length)}#${operation}` : operation;

const sources = (frm, target) =>
	joining(frm, target).map((b) => ({ name: b.branch_name, merge: b.merge_operation }));

const target_keys = (frm, target) => stages_of(frm, target).map((s) => s.operation);

const stage_order = (frm, operation) => all_stages(frm).findIndex((s) => s.operation === operation);

const tier_links = (frm) => {
	const walk = (tier, target) => [
		{ name: TIER + tier.key, merge: stage_key(target, tier.operation) },
		...(frm.__route_tree ? tier.children.flatMap((child) => walk(child, TIER + tier.key)) : []),
	];
	return top_tiers(frm).flatMap((tier) => walk(tier, MAIN));
};

const columns = (frm, target = MAIN, seen = []) => {
	if (seen.includes(target)) return [];
	const inner = sources(frm, target);
	const half = Math.ceil(inner.length / 2);
	const by_merge = (rows) =>
		[...rows].sort((a, b) => stage_order(frm, a.merge) - stage_order(frm, b.merge));
	const lay = (rows) => rows.flatMap((src) => columns(frm, src.name, [...seen, target]));
	return [...lay(by_merge(inner.slice(0, half)).reverse()), target, ...lay(by_merge(inner.slice(half)))];
};

const visible_columns = (frm) => {
	const placed = columns(frm);
	const lost = branches(frm)
		.map((b) => b.branch_name)
		.filter((name) => !placed.includes(name));
	return [...placed, ...lost];
};

const renumber = (rows) => rows.map((row, i) => Object.assign(row, { idx: i + 1 }));

const changed = (frm) => {
	["stages", "branches", "stage_buttons", "stage_hooks"].forEach((field) => frm.refresh_field(field));
	frm.dirty();
	render(frm);
};

const drop_rows = (frm, field, unwanted) => {
	const rows = frm.doc[field] || [];
	rows.filter(unwanted).forEach((row) => frappe.model.clear_doc(row.doctype, row.name));
	frm.doc[field] = renumber(sorted(rows.filter((row) => !unwanted(row))));
};

const place_stages = (frm, names_by_branch) => {
	const by_name = Object.fromEntries(all_stages(frm).map((s) => [s.name, s]));
	const order = [...branches(frm).map((b) => b.branch_name), MAIN].flatMap((branch) =>
		(names_by_branch[branch] || []).map((name) =>
			Object.assign(by_name[name], { branch: branch || null })
		)
	);
	frm.doc.stages = renumber(order);
};

const regroup = (frm) =>
	place_stages(
		frm,
		Object.fromEntries(
			[MAIN, ...branches(frm).map((b) => b.branch_name)].map((name) => [
				name,
				stages_of(frm, name).map((s) => s.name),
			])
		)
	);

const bom_names = (frm) =>
	sorted(frm.doc.boms)
		.map((row) => row.bom)
		.filter(Boolean);

const load_context = (frm) =>
	Promise.all([
		frappe.xcall("erpnext.manufacturing.flow.actions.available"),
		frappe.xcall(`${ROUTE_METHOD}.operations`, { boms: bom_names(frm) }),
		frm.is_new()
			? Promise.resolve([])
			: frappe.xcall(`${ROUTE_METHOD}.suggested_boms`, { route: frm.doc.name }),
		frm.is_new()
			? Promise.resolve(null)
			: frappe.xcall("erpnext.manufacturing.flow.overview.summary", {
					route: frm.doc.name,
					work_order: frm.__route_order || null,
					sales_order: frm.__route_sales_order || null,
			  }),
		frm.is_new()
			? Promise.resolve([])
			: frappe.xcall(`${ROUTE_METHOD}.bom_problems`, { route: frm.doc.name }),
		frappe.xcall("erpnext.manufacturing.flow.buttons.available"),
		frappe.xcall(`${ROUTE_METHOD}.parts_per_item`, { boms: bom_names(frm) }),
		frm.is_new() || frm.is_dirty()
			? frappe.xcall("erpnext.manufacturing.flow.overview.draft_tiers", {
					boms: bom_names(frm),
					route: frm.is_new() ? null : frm.doc.name,
					company: frm.doc.company || null,
			  })
			: Promise.resolve(null),
	]).then(([actions, operations, suggested, summary, problems, buttons, pieces, draft_tiers]) => {
		frm.__route = {
			actions,
			operations,
			suggested,
			summary,
			problems,
			buttons,
			pieces,
			draft_tiers,
		};
		render(frm);
	});

const context = (frm) =>
	frm.__route || { actions: {}, operations: [], suggested: [], summary: null, problems: [], buttons: [] };

const problems_html = (frm) => {
	const found = context(frm).problems.filter((row) => row.problems.length);
	return found.length
		? `<div class="alert alert-danger re-problems"><b>${__(
				"The route does not fit the bills of materials"
		  )}</b>${found
				.map(
					(row) =>
						`<div class="mt-2">${re_esc(row.bom)} · ${re_esc(
							row.item_name
						)}<ul class="mb-0">${row.problems
							.map((text) => `<li>${re_esc(text)}</li>`)
							.join("")}</ul></div>`
				)
				.join("")}</div>`
		: "";
};
const is_overview = (frm) => frm.__route_mode === "overview" && !!context(frm).summary;
const suggested = (frm) => context(frm).suggested.filter((row) => !bom_names(frm).includes(row.name));

const suggestion_label = (row) =>
	[
		`${re_esc(row.item_name || row.item)} (${re_esc(row.name)})`,
		row.skipped.length ? __("skips: {0}", [re_esc(row.skipped.join(", "))]) : "",
	]
		.filter(Boolean)
		.join(" — ");

const add_suggested = (frm) => {
	const dialog = new frappe.ui.Dialog({
		title: __("Bills of materials that fit the route"),
		fields: [
			{
				fieldname: "boms",
				fieldtype: "MultiCheck",
				columns: 1,
				options: suggested(frm).map((row) => ({ value: row.name, label: suggestion_label(row) })),
			},
		],
		primary_action_label: __("Add to Route"),
		primary_action: () => {
			const chosen = suggested(frm).filter((row) =>
				(dialog.get_value("boms") || []).includes(row.name)
			);
			chosen.forEach((row) =>
				frm.add_child("boms", { bom: row.name, item_code: row.item, item_name: row.item_name })
			);
			dialog.hide();
			if (!chosen.length) return;
			frm.refresh_field("boms");
			frm.dirty();
			render(frm);
		},
	});
	dialog.show();
};

const fill_from_bom = (frm) =>
	Promise.all(bom_names(frm).map((bom) => frappe.xcall(`${ROUTE_METHOD}.stages_from_bom`, { bom }))).then(
		(lists) => {
			const rows = lists
				.flat()
				.filter((row, i, all) => all.findIndex((other) => other.operation === row.operation) === i);
			const known = all_stages(frm).map((s) => s.operation);
			const missing = rows.filter((row) => !known.includes(row.operation));
			if (!missing.length) {
				frappe.show_alert({
					message: __("Every operation of the BOM is already a stage"),
					indicator: "blue",
				});
				return;
			}
			missing.forEach(({ stage_name, operation }) =>
				frm.add_child("stages", { stage_name, operation, inspection_every: 1 })
			);
			const last = rows.find((row) => row.enters_stock) || rows[rows.length - 1];
			if (!stock_operation(frm)) {
				frm.add_child("stage_hooks", {
					operation: last.operation,
					event: "After Pass",
					action: "enter_stock",
				});
			}
			regroup(frm);
			changed(frm);
		}
	);

const free_operations = (frm, current) => {
	const taken = all_stages(frm).map((s) => s.operation);
	return context(frm).operations.filter((name) => name === current || !taken.includes(name));
};

const operation_field = (frm, branch, current) =>
	branch && !BOM_TRACKS.includes(branch_row(frm, branch)?.tracks)
		? { fieldname: "operation", fieldtype: "Link", options: "Operation", label: __("Operation"), reqd: 1 }
		: {
				fieldname: "operation",
				fieldtype: "Select",
				options: ["", ...free_operations(frm, current)],
				label: __("Operation"),
				description: __("Operations come from the bills of materials of the route"),
				reqd: 1,
		  };

const is_counted = (frm, branch) => Boolean(branch) && branch_row(frm, branch)?.tracks === "Quantity";

const stage_fields = (frm, branch, stage) => [
	operation_field(frm, branch, stage?.operation),
	{
		fieldname: "stage_name",
		fieldtype: "Data",
		label: __("Stage"),
		description: __("Empty: as the operation"),
	},
	...(is_counted(frm, branch) ? [] : unit_stage_fields(frm)),
];

const unit_stage_fields = (frm) => [
	{ fieldname: "needs_workstation", fieldtype: "Check", label: __("Scan the Machine") },
	{ fieldtype: "Column Break" },
	{ fieldname: "instructions", fieldtype: "Small Text", label: __("Instructions") },
	{ fieldtype: "Section Break", label: __("Stage Inspection") },
	{
		fieldname: "inspection",
		fieldtype: "Select",
		label: __("How to Inspect"),
		options: [
			{ value: "", label: __("Not measured") },
			{ value: "Manual", label: re_name("Process Route Stage", "Manual") },
			{ value: "Device", label: re_name("Process Route Stage", "Device") },
		],
	},
	{
		fieldname: "inspection_template",
		fieldtype: "Link",
		options: "Quality Inspection Template",
		label: __("Measurement"),
		depends_on: "inspection",
		mandatory_depends_on: "inspection",
	},
	{
		fieldname: "auto_pass",
		fieldtype: "Check",
		label: __("Passed Measurement Closes the Stage"),
		depends_on: "eval:doc.inspection === 'Device'",
		description: __("Off: the worker presses «Stage Passed» after the measurement"),
	},
	{ fieldtype: "Column Break" },
	{
		fieldname: "inspection_every",
		fieldtype: "Int",
		label: __("Inspect Every Nth Unit"),
		default: 1,
		depends_on: "inspection",
		description: __("1: every unit. 3: the 3rd, 6th, 9th unit of the order, in the order they arrive"),
	},
	{
		fieldtype: "Section Break",
		label: __("Post Buttons"),
		description: __(
			"«Stage Passed» is always there; these are the extra buttons the post shows on this stage"
		),
	},
	{ fieldname: "allow_repair", fieldtype: "Check", label: __("Button: Send to Repair"), default: 1 },
	{ fieldname: "allow_cancel", fieldtype: "Check", label: __("Button: Cancel the Stage"), default: 1 },
	{ fieldtype: "Column Break" },
	...context(frm).buttons.map((button) => ({
		fieldname: button_key(button.name),
		fieldtype: "Check",
		label: re_esc(button.name),
	})),
	{
		fieldtype: "HTML",
		options: `<a href="/desk/flow-button" target="_blank">${__("Set up buttons")} →</a>`,
	},
];

const button_key = (name) => `button__${name}`;

const STAGE_BUTTONS = [
	["allow_repair", "Button: Send to Repair"],
	["allow_cancel", "Button: Cancel the Stage"],
];

const buttons_of = (frm, operation) =>
	sorted(frm.doc.stage_buttons)
		.filter((row) => row.operation === operation)
		.map((row) => row.button);

const save_buttons = (frm, operation, values) => {
	const shown = context(frm).buttons.map((button) => button.name);
	const wanted = shown.filter((name) => values[button_key(name)]);
	const had = buttons_of(frm, operation);
	const gone = (row) =>
		row.operation === operation && shown.includes(row.button) && !wanted.includes(row.button);
	drop_rows(frm, "stage_buttons", gone);
	drop_rows(frm, "stage_hooks", (row) => row.event === "Button" && gone(row));
	wanted
		.filter((name) => !had.includes(name))
		.forEach((button) => frm.add_child("stage_buttons", { operation, button }));
};

const rename_operation = (frm, from, to) => {
	if (!from || from === to) return;
	[...(frm.doc.stage_hooks || []), ...(frm.doc.stage_buttons || [])]
		.filter((row) => row.operation === from)
		.forEach((row) => (row.operation = to));
	(frm.doc.branches || [])
		.filter((b) => b.merge_operation === from)
		.forEach((b) => (b.merge_operation = to));
};

const edit_stage = (frm, branch, stage) => {
	const dialog = new frappe.ui.Dialog({
		title: stage ? stage.stage_name : __("Add Stage"),
		size: "large",
		fields: stage_fields(frm, branch, stage),
		primary_action_label: __("Apply"),
		primary_action: (values) => {
			rename_operation(frm, stage?.operation, values.operation);
			const target = stage || frm.add_child("stages", { branch: branch || null });
			Object.assign(target, {
				operation: values.operation,
				stage_name: values.stage_name || values.operation,
				needs_workstation: values.needs_workstation ? 1 : 0,
				instructions: values.instructions || null,
				inspection: values.inspection || "",
				inspection_template: (values.inspection && values.inspection_template) || null,
				inspection_every: cint(values.inspection_every) || 1,
				auto_pass: values.inspection === "Device" && values.auto_pass ? 1 : 0,
				...Object.fromEntries(STAGE_BUTTONS.map(([key]) => [key, values[key] ? 1 : 0])),
			});
			save_buttons(frm, values.operation, values);
			dialog.hide();
			regroup(frm);
			changed(frm);
		},
		...(stage && {
			secondary_action_label: __("Delete"),
			secondary_action: () => {
				dialog.hide();
				delete_stage(frm, stage);
			},
		}),
	});
	if (stage)
		dialog.set_values({
			...stage,
			inspection: stage.inspection || "",
			...Object.fromEntries(buttons_of(frm, stage.operation).map((name) => [button_key(name), 1])),
		});
	dialog.show();
};

const delete_stage = (frm, stage) => {
	const blocked = branches(frm).find((b) => b.merge_operation === stage.operation);
	if (blocked) {
		frappe.msgprint(
			__("Branch {0} joins at this stage: change the branch first", [re_esc(blocked.branch_name)])
		);
		return;
	}
	drop_rows(frm, "stage_hooks", (h) => h.operation === stage.operation);
	drop_rows(frm, "stage_buttons", (row) => row.operation === stage.operation);
	drop_rows(frm, "stages", (s) => s.name === stage.name);
	changed(frm);
};

const branch_fields = (targets, tracks = TRACKS) => [
	{ fieldname: "branch_name", fieldtype: "Data", label: __("Route Branch"), reqd: 1 },
	{
		fieldname: "tracks",
		fieldtype: "Select",
		label: __("What Moves"),
		options: tracks.map((value) => ({ value, label: re_name("Process Route Branch", value) })),
		default: tracks[0],
		description: __(
			"Parts with numbers: each part has its own number and is scanned in at the joining stage. Parts without numbers: the post enters how many are done, how many go into one item is set in the BOM operations. Marking of blanks: a blank gets a label, its number becomes the number of the product. Material inspection: received material is inspected on its own workplaces"
		),
		reqd: 1,
	},
	{
		fieldname: "merge_operation",
		fieldtype: "Select",
		label: __("Joins at Stage"),
		options: targets.map((s) => ({ value: s.operation, label: s.stage_name })),
		reqd: 1,
	},
	{
		fieldname: "when_short",
		fieldtype: "Select",
		label: __("When Pieces Run Short"),
		options: ["Stop", "Warn"].map((value) => ({
			value,
			label: re_name("Process Route Branch", value),
		})),
		default: "Stop",
		depends_on: "eval:doc.tracks === 'Quantity'",
		description: __(
			"Stop: the next stage waits until the pieces are recorded. Warn: it goes on with a warning and the count may go below zero"
		),
	},
];

const branch_values = (values) => ({
	...values,
	when_short: values.when_short || "Stop",
});

const hook_fits = (frm, hook, tracks) =>
	context(frm).actions[hook.action]?.tracks.includes(tracks) &&
	(tracks !== "Quantity" || ["Before Pass", "After Pass"].includes(hook.event));

const lost_settings = (frm, stages, tracks) =>
	stages
		.map((s) => ({
			stage: s,
			texts: [
				...(tracks === "Quantity"
					? [
							s.inspection && __("Measurement"),
							s.needs_workstation && __("Scan the Machine"),
							...buttons_of(frm, s.operation),
					  ]
					: []),
				...hooks_of(frm, s.operation)
					.filter((h) => h.action !== "enter_stock" && !hook_fits(frm, h, tracks))
					.map((h) => __(context(frm).actions[h.action]?.label || h.action)),
			].filter(Boolean),
		}))
		.filter((row) => row.texts.length);

const clear_unfit = (frm, stages, tracks) => {
	const operations = stages.map((s) => s.operation);
	drop_rows(
		frm,
		"stage_hooks",
		(h) => operations.includes(h.operation) && h.action !== "enter_stock" && !hook_fits(frm, h, tracks)
	);
	if (tracks !== "Quantity") return;
	drop_rows(frm, "stage_buttons", (row) => operations.includes(row.operation));
	stages.forEach((s) =>
		Object.assign(s, { inspection: "", inspection_template: null, auto_pass: 0, needs_workstation: 0 })
	);
};

const with_fitting_settings = (frm, stages, tracks, apply) => {
	const lost = lost_settings(frm, stages, tracks);
	const run = () => {
		clear_unfit(frm, stages, tracks);
		apply();
	};
	if (!lost.length) return run();
	frappe.confirm(
		`${__("These settings do not work on a branch of this type and will be removed:")}<ul>${lost
			.map((row) => `<li>${re_esc(row.stage.stage_name)}: ${re_esc(row.texts.join(", "))}</li>`)
			.join("")}</ul>`,
		run
	);
};

const edit_branch = (frm, row) => {
	const targets = all_stages(frm).filter((s) => !row || (s.branch || MAIN) !== row.branch_name);
	const dialog = new frappe.ui.Dialog({
		title: row ? row.branch_name : __("Add Branch"),
		fields: branch_fields(targets),
		primary_action_label: __("Apply"),
		primary_action: (values) => {
			const old = row?.branch_name;
			const own = old ? stages_of(frm, old) : [];
			with_fitting_settings(frm, own, values.tracks, () => {
				Object.assign(row || frm.add_child("branches"), branch_values(values));
				own.forEach((s) => (s.branch = values.branch_name));
				dialog.hide();
				regroup(frm);
				changed(frm);
			});
		},
		...(row && {
			secondary_action_label: __("Delete"),
			secondary_action: () => {
				dialog.hide();
				delete_branch(frm, row);
			},
		}),
	});
	if (row)
		dialog.set_values({
			...row,
			when_short: row.when_short || "Stop",
		});
	dialog.show();
};

const picked = (frm) => all_stages(frm).filter((s) => (frm.__route_picked || []).includes(s.name));

const can_pick = (frm, s) => !s.branch || BOM_TRACKS.includes(branch_row(frm, s.branch)?.tracks);

const toggle_pick = (frm, stage) => {
	const names = picked(frm)
		.filter((s) => (s.branch || MAIN) === (stage.branch || MAIN))
		.map((s) => s.name);
	frm.__route_picked = names.includes(stage.name)
		? names.filter((name) => name !== stage.name)
		: [...names, stage.name];
};

const branches_into = (frm, stages) => {
	const operations = stages.map((s) => s.operation);
	return branches(frm).filter((b) => operations.includes(b.merge_operation));
};

const upstream_names = (frm, stages) =>
	branches_into(frm, stages).flatMap((b) => [
		b.branch_name,
		...upstream_names(frm, stages_of(frm, b.branch_name)),
	]);

const tracks_for = (frm, source, inner) => {
	if (source && branch_row(frm, source)?.tracks === "Quantity") return ["Quantity"];
	if (inner.some((b) => b.tracks !== "Quantity")) return ["Unit"];
	return source || inner.length ? BOM_TRACKS : TRACKS;
};

const move_stock_entry = (frm, stages) => {
	const hook = (frm.doc.stage_hooks || []).find((h) => h.action === "enter_stock");
	if (!hook || !stages.some((s) => s.operation === hook.operation)) return;
	const last = stages_of(frm, MAIN)
		.filter((s) => !stages.includes(s))
		.pop();
	hook.operation = last.operation;
	frappe.show_alert({
		message: __("The unit now enters stock at stage {0}", [re_esc(last.stage_name)]),
		indicator: "blue",
	});
};

const extract_branch = (frm) => {
	const stages = picked(frm);
	const source = stages[0].branch || MAIN;
	const column = stages_of(frm, source);
	const rest = column.filter((s) => !stages.includes(s));
	if (!rest.length) {
		frappe.msgprint(__("Leave at least one stage in place: the branch has to join something"));
		return;
	}
	const upstream = upstream_names(frm, stages);
	const targets = all_stages(frm).filter((s) => !stages.includes(s) && !upstream.includes(s.branch));
	const next = rest.find((s) => s.idx > stages[stages.length - 1].idx);
	const dialog = new frappe.ui.Dialog({
		title: __("Move to a Branch"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p class="text-muted">${stages.map((s) => re_esc(s.stage_name)).join(" → ")}</p>`,
			},
			...branch_fields(targets, tracks_for(frm, source, branches_into(frm, stages))),
		],
		primary_action_label: __("Move to a Branch"),
		primary_action: (values) => {
			if (branch_row(frm, values.branch_name)) {
				frappe.msgprint(__("Branch {0} already exists", [re_esc(values.branch_name)]));
				return;
			}
			with_fitting_settings(frm, stages, values.tracks, () => {
				if (!source) move_stock_entry(frm, stages);
				frm.add_child("branches", branch_values(values));
				stages.forEach((s) => (s.branch = values.branch_name));
				frm.__route_picked = [];
				dialog.hide();
				regroup(frm);
				changed(frm);
			});
		},
	});
	if (next) dialog.set_value("merge_operation", next.operation);
	dialog.show();
};

const delete_branch = (frm, row) =>
	frappe.confirm(__("Delete branch {0} with its stages?", [re_esc(row.branch_name)]), () => {
		const operations = stages_of(frm, row.branch_name).map((s) => s.operation);
		drop_rows(frm, "stage_hooks", (h) => operations.includes(h.operation));
		drop_rows(frm, "stage_buttons", (row) => operations.includes(row.operation));
		drop_rows(frm, "stages", (s) => s.branch === row.branch_name);
		drop_rows(frm, "branches", (b) => b.name === row.name);
		changed(frm);
	});

const tracks_at = (frm, operation) => {
	const branch = all_stages(frm).find((s) => s.operation === operation)?.branch;
	return branch ? branch_row(frm, branch)?.tracks : "Unit";
};

const edit_hook = (frm, operation, hook) => {
	const tracks = tracks_at(frm, operation);
	const actions = Object.fromEntries(
		Object.entries(context(frm).actions).filter(([, a]) => a.tracks.includes(tracks))
	);
	const stage_buttons = buttons_of(frm, operation);
	const events_with = EVENTS.filter(
		(event) =>
			(event !== "Button" || stage_buttons.length) &&
			Object.values(actions).some((a) => a.events.includes(event))
	);
	const actions_on = (event) =>
		Object.entries(actions)
			.filter(([, a]) => a.events.includes(event))
			.map(([value, a]) => ({ value, label: a.label }));
	const given = hook_values(hook);
	const param_fields = Object.entries(actions).flatMap(([name, a]) =>
		a.params.map((p) => ({
			fieldname: param_key(name, p.fieldname),
			fieldtype: p.fieldtype,
			label: p.label,
			options: p.options,
			description: p.description,
			default: hook?.action === name ? given[p.fieldname] : undefined,
			depends_on: `eval:doc.action === ${JSON.stringify(name)}`,
			mandatory_depends_on: p.reqd ? `eval:doc.action === ${JSON.stringify(name)}` : undefined,
			...(p.filters && { get_query: () => ({ filters: p.filters }) }),
		}))
	);
	const first = hook?.event || "After Pass";
	const dialog = new frappe.ui.Dialog({
		title: __("Hook"),
		fields: [
			{
				fieldname: "event",
				fieldtype: "Select",
				label: __("Event"),
				options: events_with.map((value) => ({ value, label: re_name("Process Route", value) })),
				default: first,
				reqd: 1,
				onchange: () => {
					const options = actions_on(dialog.get_value("event"));
					dialog.set_df_property("action", "options", options);
					const current = dialog.get_value("action") || hook?.action;
					const kept = options.find((option) => option.value === current) || options[0];
					dialog.set_value("action", kept?.value);
				},
			},
			{
				fieldname: "button",
				fieldtype: "Select",
				label: __("Post Button"),
				options: stage_buttons,
				default: hook?.button || stage_buttons[0],
				depends_on: "eval:doc.event === 'Button'",
				mandatory_depends_on: "eval:doc.event === 'Button'",
			},
			{
				fieldname: "action",
				fieldtype: "Select",
				label: __("Action"),
				options: actions_on(first),
				default: hook?.action || actions_on(first)[0]?.value,
				reqd: 1,
				onchange: () => show_about(),
			},
			{ fieldname: "about", fieldtype: "HTML" },
			...param_fields,
		],
		primary_action_label: __("Apply"),
		primary_action: (values) => {
			const params = Object.fromEntries(
				actions[values.action].params
					.map((p) => [p.fieldname, values[param_key(values.action, p.fieldname)]])
					.filter(([, value]) => value !== undefined && value !== null && value !== "")
			);
			Object.assign(hook || frm.add_child("stage_hooks", { operation }), {
				event: values.event,
				button: values.event === "Button" ? values.button : null,
				action: values.action,
				params: Object.keys(params).length ? JSON.stringify(params) : null,
			});
			dialog.hide();
			changed(frm);
		},
		...(hook && {
			secondary_action_label: __("Delete"),
			secondary_action: () => {
				dialog.hide();
				drop_rows(frm, "stage_hooks", (h) => h.name === hook.name);
				changed(frm);
			},
		}),
	});
	const show_about = () => {
		const name = dialog.get_value("action");
		const action = actions[name];
		dialog.fields_dict.about.$wrapper.html(
			action
				? `<div class="text-muted small">${frappe.markdown(action.description || "")}</div>
					<a href="/desk/flow-hook/${encodeURIComponent(name)}" target="_blank">${__("Open hook")} →</a>`
				: ""
		);
	};
	dialog.show();
	show_about();
};

const param_key = (action, fieldname) => `p__${action}__${fieldname}`;

const hook_values = (hook) => {
	try {
		return hook?.params ? JSON.parse(hook.params) : {};
	} catch {
		return {};
	}
};

const hook_html = (frm, h, number) => {
	const label = context(frm).actions[h.action]?.label || h.action;
	const given = hook_values(h);
	const param = (context(frm).actions[h.action]?.params || [])
		.filter(
			(p) =>
				given[p.fieldname] !== undefined && given[p.fieldname] !== "" && given[p.fieldname] !== null
		)
		.filter((p) => p.fieldtype !== "Check" || cint(given[p.fieldname]))
		.map((p) => (p.fieldtype === "Check" ? p.label : given[p.fieldname]))
		.join(", ");
	return `<button class="re-hook" data-hook="${re_esc(
		h.name
	)}"><i class="re-hook-no">${number}</i><span>${re_esc(
		h.event === "Button" ? `«${h.button}»` : re_name("Process Route", h.event)
	)}</span> ${re_esc(label)}${param ? `: ${re_esc(param)}` : ""}</button>`;
};

const folded = (frm, s, lines) => {
	const open = (frm.__route_open || []).includes(s.operation);
	const shown = open || lines.length <= PARTS_SHOWN + 1 ? lines : lines.slice(0, PARTS_SHOWN);
	const toggle =
		lines.length > PARTS_SHOWN + 1
			? `<button class="re-more" data-operation="${re_esc(s.operation)}">${
					open ? __("Collapse") : __("{0} more", [lines.length - PARTS_SHOWN])
			  }</button>`
			: "";
	return `${shown.join("")}${toggle}`;
};

const norm_mark = (row) =>
	row.blank
		? `<span class="re-mark">${__("blank")}</span>`
		: row.scan
		? `<span class="re-mark">${__("scan")}</span>`
		: "";

const norm_html = (row) =>
	`<div class="re-line re-part" title="${re_esc(row.item_code)}"><span>${re_esc(row.item_name)} ${norm_mark(
		row
	)}</span><b>${re_num(row.qty)} ${re_esc(row.uom || "")}</b></div>`;

const norms_html = (frm, s) => {
	const norms = frm.__route_norms;
	if (!norms) return "";
	const rows = norms.rows.filter((row) => row.operation === s.operation);
	return rows.length
		? `<div class="re-norms"><div class="re-norms-head">${__("Norm per unit")}</div>${folded(
				frm,
				s,
				rows.map(norm_html)
		  )}</div>`
		: "";
};

const inspection_text = (s) =>
	[
		re_name("Process Route Stage", s.inspection),
		s.inspection_template,
		cint(s.inspection_every) > 1 ? __("every {0}th", [cint(s.inspection_every)]) : "",
	]
		.filter(Boolean)
		.join(" · ");

const CHECKLIST_METHOD = "erpnext.manufacturing.flow.checklist";

const checklist_items = (frm, s) => {
	const info = frm.__route_checklists;
	if (!info || !s.operation) return [];
	const tracks = tracks_at(frm, s.operation);
	if (!["Blank", "Batch"].includes(tracks)) return [info.product];
	const merge = branches(frm).find((b) => b.branch_name === s.branch)?.merge_operation;
	const kind = tracks === "Blank" ? "blank" : "batch";
	const seen = info.materials.filter((row) => row[kind] && row.operation === merge);
	return seen.filter((row, i) => seen.findIndex((other) => other.item === row.item) === i);
};

const checklist_owners = (frm, s) =>
	checklist_items(frm, s)
		.flatMap((row) => [
			{ value: row.item, label: __("Only {0}", [row.item_name || row.item]) },
			...(row.template
				? [
						{
							value: row.template,
							label: __("All variants of {0}", [row.template_name || row.template]),
							template: row.template_name || row.template,
						},
				  ]
				: []),
		])
		.filter((row, i, all) => all.findIndex((other) => other.value === row.value) === i);

const checklist_at = (frm, s) =>
	checklist_owners(frm, s)
		.map((owner) =>
			frm.__route_checklists.checklists.find(
				(row) => row.operation === s.operation && row.item === owner.value
			)
		)
		.find(Boolean);

const checklist_html = (frm, s) => {
	const owners = checklist_owners(frm, s);
	if (!frm.__route_checklists || !s.operation) return "";
	if (tracks_at(frm, s.operation) === "Batch" && !s.inspection_template)
		return `<div class="re-line">${__(
			"Checklist: set the measurement first, the post opens it with the batch"
		)}</div>`;
	if (!owners.length)
		return `<div class="re-line">${__("Checklist: this BOM has no material for this branch")}</div>`;
	const row = checklist_at(frm, s);
	const owner = row && owners.find((o) => o.value === row.item);
	const enforced = hooks_of(frm, s.operation).some((h) => h.action === "check_checklist");
	if (!row)
		return `<button class="re-checklist re-add-hook" data-operation="${re_esc(
			s.operation
		)}"><i class="fa fa-check-square-o"></i> + ${__("Checklist")}</button>`;
	const notes = [
		__("{0} steps, {1} required", [row.steps, row.required]),
		row.instruction || row.file ? __("instruction") : "",
		owner.template ? __("from template {0}", [owner.template]) : "",
		row.enabled ? "" : __("disabled"),
	].filter(Boolean);
	return `<div class="re-line re-checklist ${row.enabled ? "" : "re-off"}" data-operation="${re_esc(
		s.operation
	)}" title="${re_esc(
		__("Edit checklist")
	)}"><div class="re-checklist-head"><i class="fa fa-check-square-o"></i> ${__(
		"Checklist"
	)}</div><div>${re_esc(notes.join(" · "))}</div>${
		enforced || !row.enabled
			? ""
			: `<div class="re-checklist-warn">${__("does not block: no «Checklist closed» hook")}</div>`
	}</div>`;
};

const edit_checklist = (frm, operation) => {
	const stage = all_stages(frm).find((s) => s.operation === operation);
	const owners = checklist_owners(frm, stage);
	const current = checklist_at(frm, stage);
	const owner = current?.item || owners[0].value;
	const dialog = new frappe.ui.Dialog({
		title: __("Checklist: {0}", [stage?.stage_name || operation]),
		size: "large",
		fields: [
			{
				fieldname: "owner",
				fieldtype: "Select",
				label: __("Applies To"),
				options: owners.map(({ value, label }) => ({ value, label })),
				default: owner,
				description: __(
					"A variant's own checklist wins over the template's. The checklist works without a new route version."
				),
			},
			{ fieldname: "enabled", fieldtype: "Check", label: __("Enabled"), default: 1 },
			{ fieldname: "instruction", fieldtype: "Text Editor", label: __("Instruction") },
			{ fieldname: "instruction_file", fieldtype: "Attach", label: __("Instruction File") },
			{
				fieldname: "steps",
				fieldtype: "Table",
				label: __("Steps"),
				cannot_add_rows: false,
				in_place_edit: true,
				data: [],
				fields: [
					{
						fieldname: "step",
						fieldtype: "Small Text",
						label: __("Step"),
						in_list_view: 1,
						reqd: 1,
					},
					{
						fieldname: "required",
						fieldtype: "Check",
						label: __("Required"),
						in_list_view: 1,
						default: 1,
						columns: 1,
					},
					{ fieldname: "row_id", fieldtype: "Data", hidden: 1 },
				],
			},
		],
		primary_action_label: __("Save"),
		primary_action: (values) =>
			frappe
				.xcall(`${CHECKLIST_METHOD}.save`, {
					item: values.owner,
					operation,
					steps: JSON.stringify(values.steps || []),
					instruction: values.instruction || null,
					instruction_file: values.instruction_file || null,
					enabled: values.enabled ? 1 : 0,
				})
				.then(() => {
					dialog.hide();
					frappe.show_alert({ message: __("Checklist saved"), indicator: "green" });
					frm.__route_steps = null;
					return load_checklists(frm).then(() => render(frm));
				}),
	});
	const fill = (item) =>
		frappe.xcall(`${CHECKLIST_METHOD}.load`, { item, operation }).then((doc) => {
			dialog.set_value("enabled", doc ? doc.enabled : 1);
			dialog.set_value("instruction", doc?.instruction || "");
			dialog.set_value("instruction_file", doc?.instruction_file || "");
			dialog.fields_dict.steps.df.data = (doc?.steps || []).map((row) => ({ ...row }));
			dialog.fields_dict.steps.grid.refresh();
		});
	dialog.fields_dict.owner.$input.on("change", () => fill(dialog.get_value("owner")));
	dialog.add_custom_action(__("Open the Form"), () =>
		current ? frappe.set_route("Form", "Operation Checklist", current.name) : null
	);
	fill(owner).then(() => dialog.show());
};

const load_checklists = (frm) =>
	frm.__route_norms?.bom
		? frappe
				.xcall(`${CHECKLIST_METHOD}.for_route`, { route: frm.doc.name, bom: frm.__route_norms.bom })
				.then((info) => (frm.__route_checklists = info))
		: Promise.resolve((frm.__route_checklists = null));

const buttons_text = (frm, s) =>
	[
		...STAGE_BUTTONS.filter(([key]) => s[key]).map(([, label]) => __(label).replace(/^.*?:\s*/, "")),
		...buttons_of(frm, s.operation),
	].join(" · ");

const settings_html = (frm, s) => {
	const counted = is_counted(frm, s.branch);
	return `
		${s.needs_workstation ? `<div class="re-line"><i class="fa fa-cog"></i> ${__("Scan the Machine")}</div>` : ""}
		<div class="re-line re-buttons"><i class="fa fa-hand-pointer-o"></i> ${re_esc(
			counted
				? __("The post enters how many are done")
				: buttons_text(frm, s) || __("Only «Stage Passed»")
		)}</div>
		${
			s.inspection
				? `<div class="re-line re-inspect"><i class="fa fa-tachometer"></i> ${re_esc(
						inspection_text(s)
				  )}</div>`
				: ""
		}
		${norms_html(frm, s)}
		${checklist_html(frm, s)}
		${hooks_of(frm, s.operation)
			.map((h, i) => hook_html(frm, h, i + 1))
			.join("")}
		${
			Object.values(context(frm).actions).some((a) => a.tracks.includes(tracks_at(frm, s.operation)))
				? `<button class="re-add-hook" data-operation="${re_esc(s.operation)}">+ ${__(
						"Hook"
				  )}</button>`
				: ""
		}`;
};

const part_html = (p) =>
	p.needed
		? `<div class="re-line re-part ${p.short ? "re-short" : ""}" title="${re_esc(
				p.item_code
		  )}"><span>${re_esc(p.item_name)}</span><b>${__("{0}, need {1}", [
				re_num(p.stock),
				re_num(p.needed),
		  ])}</b></div>`
		: "";

const count_html = (label, value, style = "") =>
	value ? `<span class="re-count ${style}"><b>${re_num(value)}</b> ${label}</span>` : "";

const stage_parts = (frm, s) =>
	context(frm).summary.parts.filter(
		(p) => p.operation === s.operation || (!p.operation && s.operation === stock_operation(frm))
	);

const norm_lines = (frm, s) =>
	(frm.__route_norms?.rows || []).filter((row) => row.operation === s.operation).map(norm_html);

const norms_only_html = (frm, s, plain) => {
	const lines = norm_lines(frm, s);
	return `${
		lines.length || plain
			? folded(frm, s, lines)
			: `<div class="re-line">${__("This BOM consumes nothing here")}</div>`
	}${checklist_html(frm, s)}`;
};

const overview_html = (frm, s) => {
	const counts = context(frm).summary.stages.find((row) => row.operation === s.operation) || {};
	if (counts.counted)
		return `
		<div class="re-line">${__("Done {0} of {1}", [re_num(counts.passed), re_num(counts.needed)])}</div>
		<div class="re-counts">
			${count_html(__("can be made now"), counts.waiting, "re-now")}
			${count_html(__("rejected"), counts.scrapped, "re-bad")}
		</div>
		${folded(frm, s, stage_parts(frm, s).map(part_html).filter(Boolean))}`;
	return `
		<div class="re-counts">
			${count_html(__("waiting"), counts.waiting)}
			${count_html(__("in work"), counts.working, "re-now")}
			${count_html(__("machines"), counts.machines)}
			${count_html(__("passed"), counts.passed, "re-ok")}
			${count_html(__("in repair"), counts.repair, "re-bad")}
			${count_html(__("scrapped"), counts.scrapped, "re-bad")}
		</div>
		${folded(frm, s, stage_parts(frm, s).map(part_html).filter(Boolean))}`;
};

const blank_html = (b) =>
	b.needed
		? `<div class="re-line re-part ${b.short ? "re-short" : ""}"><span>${re_esc(
				b.item_name
		  )}</span><b>${__("{0} of {1} marked", [
				re_num(b.ready),
				re_num(b.needed),
		  ])}</b></div><div class="re-line text-muted">${__("{0} in stock", [re_num(b.stock)])}</div>`
		: `<div class="re-line text-muted">${re_esc(b.item_name)}: ${__("not needed now")}</div>`;

const batch_html = (b) =>
	`${part_html(b)}${
		b.to_inspect
			? `<div class="re-line">${__("{0} waiting for inspection", [re_num(b.to_inspect)])}</div>`
			: ""
	}`;

const branch_summary = (frm, name) => {
	if (!is_overview(frm) || by_norms(frm) || !name) return "";
	const row = context(frm).summary.branches.find((b) => b.branch_name === name);
	if (!row) return "";
	return `<div class="re-branch-sum">
		${row.ready === null ? "" : count_html(__("ready to join"), row.ready, "re-ok") || __("none ready")}
		${row.blanks.map(blank_html).join("")}
		${row.batches.map(batch_html).join("")}
	</div>`;
};

const pick_html = (frm, s) =>
	!is_overview(frm) && can_pick(frm, s)
		? `<input type="checkbox" class="re-pick" title="${__("Select to move to a branch")}" ${
				picked(frm).includes(s) ? "checked" : ""
		  }>`
		: "";

const steps_icon = (s) =>
	s.operation ? `<i class="fa fa-info-circle re-steps" data-operation="${re_esc(s.operation)}"></i>` : "";

const load_steps = (frm, bom) => {
	const key = [frm.doc.name, frm.doc.modified, bom].join("|");
	if (frm.__route_steps?.key !== key) {
		const found = frappe.xcall("erpnext.manufacturing.flow.stage_plan.for_route", {
			route: frm.doc.name,
			bom,
		});
		found.catch(() => (frm.__route_steps = null));
		frm.__route_steps = { key, found };
	}
	return frm.__route_steps.found;
};

const steps_html = (frm, bom, plan) => `
	<div class="re-steps-title">${__("What the worker does here")}</div>
	${
		plan?.steps.length
			? `<ol>${plan.steps.map((text) => `<li>${re_esc(text)}</li>`).join("")}</ol>`
			: `<div>${re_esc(plan?.note || __("Save the route to see the steps"))}</div>`
	}
	<div class="re-steps-foot">${__("By BOM {0}", [re_esc(bom)])}${
	frm.is_dirty() ? `<br>${__("Unsaved changes are not taken into account")}` : ""
}</div>`;

const hide_steps = () => $(".re-steps-tip").remove();

const show_steps = (frm, icon) => {
	hide_steps();
	const bom = frm.__route_norms?.bom || norm_boms(frm)[0];
	const tip = $('<div class="re-steps-tip"></div>').appendTo(document.body);
	const place = () => {
		const at = icon.getBoundingClientRect();
		const box = tip[0].getBoundingClientRect();
		const right = at.right + 8 + box.width < window.innerWidth;
		tip.css({
			left: Math.max(8, right ? at.right + 8 : at.left - box.width - 8),
			top: Math.max(8, Math.min(at.top - 8, window.innerHeight - box.height - 8)),
		});
	};
	const fill = (html) => {
		tip.html(html);
		place();
	};
	if (frm.is_new()) return fill(__("Save the route to see the steps"));
	if (!bom) return fill(__("Add a BOM to the route to see the steps"));
	fill(__("Loading..."));
	return load_steps(frm, bom).then(
		(plans) => fill(steps_html(frm, bom, plans[$(icon).attr("data-operation")])),
		hide_steps
	);
};

const card_html = (frm, s, number) => {
	const plain = s.branch && !BOM_TRACKS.includes(branch_row(frm, s.branch)?.tracks);
	const body = by_norms(frm)
		? norms_only_html(frm, s, plain)
		: is_overview(frm)
		? plain
			? ""
			: overview_html(frm, s)
		: settings_html(frm, s);
	return `
	<div class="re-card ${s.operation === stock_operation(frm) ? "re-stock" : ""}" data-name="${re_esc(
		s.name
	)}" data-operation="${re_esc(s.operation)}">
		<div class="re-name">${pick_html(frm, s)}<span class="re-no">${number}</span> ${re_esc(
		s.stage_name
	)}${steps_icon(s)}</div>
		${s.operation === stock_operation(frm) ? `<span class="re-flag">${__("Enters stock")}</span>` : ""}
		${body}
	</div>`;
};

const tier_counts_html = (s) =>
	`<div class="re-counts">${count_html(__("waiting"), s.waiting)}${count_html(
		__("in work"),
		s.working,
		"re-now"
	)}${count_html(__("passed"), s.passed, "re-ok")}${count_html(
		__("in repair"),
		s.repair,
		"re-bad"
	)}${count_html(__("scrapped"), s.scrapped, "re-bad")}</div>`;

const tier_card_html = (frm, name, tier, s, number) => {
	const key = stage_key(name, s.operation);
	const body = by_norms(frm)
		? folded(
				frm,
				{ operation: key },
				tier.norms.filter((row) => row.operation === s.operation).map(norm_html)
		  )
		: is_overview(frm)
		? tier_counts_html(s)
		: "";
	return `<div class="re-card re-tier-card" data-operation="${re_esc(key)}">
		<div class="re-name"><span class="re-no">${number}</span> ${re_esc(s.stage_name)}</div>
		${body}
	</div>`;
};

const tier_column_html = (frm, name) => {
	const tier = tier_of(frm, name);
	if (!tier) return "";
	const hidden = frm.__route_tree ? 0 : all_tiers(tier.children).length;
	return `
	<div class="re-column re-tier" data-branch="${re_esc(name)}">
		<div class="re-head">
			<b>${re_esc(tier.item_name)}</b>
			<a class="text-muted" href="/desk/process-route/${encodeURIComponent(tier.route)}">${re_esc(
		tier.route_name
	)} ↗</a>
		</div>
		${
			is_overview(frm) && !by_norms(frm)
				? `<div class="re-tier-sum">${__("Work orders: {0}", [tier.orders])} · ${__("{0} in stock", [
						re_num(tier.stock),
				  ])}</div>`
				: ""
		}
		<div class="re-cards">${tier.stages.map((s, i) => tier_card_html(frm, name, tier, s, i + 1)).join("")}</div>
		${
			tier.other_branches
				? `<div class="re-line">${__("Its route has {0} more branches", [tier.other_branches])}</div>`
				: ""
		}
		${
			hidden
				? `<button class="btn btn-xs btn-default re-tree re-tier-more">${__("{0} more tiers", [
						hidden,
				  ])}</button>`
				: ""
		}
	</div>`;
};

const subtree_html = (frm, tier) => `
	<div class="re-subtree">
		${
			frm.__route_tree && tier.children.length
				? `<div class="re-subrow">${tier.children
						.map((child) => subtree_html(frm, child))
						.join("")}</div>`
				: ""
		}
		${tier_column_html(frm, TIER + tier.key)}
	</div>`;

const tiers_html = (frm) => {
	const top = [...top_tiers(frm)].sort(
		(a, b) => stage_order(frm, a.operation) - stage_order(frm, b.operation)
	);
	return top.length
		? `<div class="re-tiers">${top.map((tier) => subtree_html(frm, tier)).join("")}</div>`
		: "";
};

const parts_text = (frm, name) => {
	const operations = stages_of(frm, name).map((s) => s.operation);
	const found = Object.values(context(frm).pieces || {}).flatMap((bom) =>
		operations.filter((operation) => bom[operation]).map((operation) => bom[operation])
	);
	const numbers = [...new Set(found)].sort((a, b) => a - b);
	return numbers.length ? __("{0} pcs per item", [numbers.join(" / ")]) : "";
};

const column_html = (frm, name) => {
	if (is_tier(name)) return tier_column_html(frm, name);
	const row = branch_row(frm, name);
	return `
	<div class="re-column" data-branch="${re_esc(name)}">
		<div class="re-head">
			<b>${re_esc(name || frm.doc.route_name || __("Main Line"))}</b>
			<span class="text-muted">${
				row
					? re_esc(
							[
								re_name("Process Route Branch", row.tracks),
								is_counted(frm, name) && parts_text(frm, name),
							]
								.filter(Boolean)
								.join(" · ")
					  )
					: __("Main Line")
			}</span>
		</div>
		<div class="re-cards">${stages_of(frm, name)
			.map((s, i) => card_html(frm, s, i + 1))
			.join("")}</div>
		${branch_summary(frm, name)}
		${is_overview(frm) ? "" : `<button class="btn btn-xs btn-default re-add-stage">${__("Add Stage")}</button>`}
	</div>`;
};

const orders_html = (frm) => {
	const { orders, open_orders, done_total } = context(frm).summary;
	const open = orders.length
		? `<b>${__("Open Work Orders", null, "Process Route")} (${
				orders.length < open_orders ? `${orders.length} / ${open_orders}` : open_orders
		  })</b><div class="re-orders-table"></div>`
		: `<div class="re-empty">${__("No open work orders on this route")}</div>`;
	const done = done_total
		? `<details class="re-done" ${frm.__route_done ? "open" : ""}><summary>${__(
				"Completed Work Orders",
				null,
				"Process Route"
		  )} (${done_total})</summary>${
				done_total > context(frm).summary.done_orders.length
					? `<div class="text-muted small">${__("Latest {0} shown", [
							context(frm).summary.done_orders.length,
					  ])}</div>`
					: ""
		  }<div class="re-done-table"></div></details>`
		: "";
	return `<div class="re-orders">${open}${done}</div>`;
};

const orders_table = (frm, parent, rows, storage_key) => {
	if (!parent.length || !rows.length) return;
	const number = (key, label) => ({
		key,
		label,
		align: "right",
		value: (o) => flt(o[key]),
		html: (o) => (o[key] ? re_num(o[key]) : ""),
	});
	new erpnext.DataTable({
		parent,
		storage_key,
		max_height: "420px",
		rows,
		columns: [
			{
				key: "name",
				label: __("Work Order"),
				pin: true,
				html: (o) => `<a href="/desk/work-order/${encodeURIComponent(o.name)}">${re_esc(o.name)}</a>`,
			},
			{ key: "item_name", label: __("Item"), html: (o) => re_esc(o.item_name || o.item_code) },
			{
				key: "sales_order",
				label: __("Sales Order"),
				html: (o) =>
					o.sales_order
						? `<a href="/desk/sales-order/${encodeURIComponent(o.sales_order)}">${re_esc(
								o.sales_order
						  )}</a>${o.customer ? ` · ${re_esc(o.customer)}` : ""}`
						: "",
			},
			{
				key: "produced_qty",
				label: __("Done"),
				align: "right",
				value: (o) => flt(o.produced_qty),
				html: (o) => __("{0} of {1}", [re_num(o.produced_qty), re_num(o.qty)]),
			},
			number("working", __("in work")),
			number("repair", __("in repair")),
			number("scrapped", __("scrapped")),
			{ key: "status_label", label: __("Status"), html: (o) => re_esc(o.status_label) },
		],
	});
};

const render_orders = (frm, $wrapper) => {
	const { orders, done_orders } = context(frm).summary;
	orders_table(frm, $wrapper.find(".re-orders-table"), orders, "process-route-orders");
	const $done = $wrapper.find(".re-done");
	const fill = () => {
		const parent = $done.find(".re-done-table");
		if (!parent.children().length) orders_table(frm, parent, done_orders, "process-route-done-orders");
	};
	if ($done.prop("open")) fill();
	$done.on("toggle", () => {
		frm.__route_done = $done.prop("open");
		if (frm.__route_done) fill();
	});
};

const sales_orders_of = (options) =>
	Object.values(Object.fromEntries(options.filter((o) => o.sales_order).map((o) => [o.sales_order, o])));

const order_select_html = (frm) => {
	const { order_options, work_order, sales_order } = context(frm).summary;
	if (!order_options.length) return "";
	const option = (value, label, selected) =>
		`<option value="${re_esc(value)}" ${selected ? "selected" : ""}>${re_esc(label)}</option>`;
	const by_customer = sales_orders_of(order_options);
	return `<select class="form-control input-xs re-order">
		${option("", __("All open work orders"), false)}
		${
			by_customer.length
				? `<optgroup label="${re_esc(__("Sales Order"))}">${by_customer
						.map((o) =>
							option(
								`so:${o.sales_order}`,
								[o.sales_order, o.customer].filter(Boolean).join(" · "),
								o.sales_order === sales_order
							)
						)
						.join("")}</optgroup>`
				: ""
		}
		<optgroup label="${re_esc(__("Work Order"))}">${order_options
		.map((o) =>
			option(
				`wo:${o.name}`,
				[o.name, o.item_name, __("{0} of {1}", [re_num(o.produced_qty), re_num(o.qty)])].join(" · "),
				o.name === work_order
			)
		)
		.join("")}</optgroup>
	</select>`;
};

const chosen_note = (summary) =>
	summary.work_order
		? __("Numbers are for the chosen work order")
		: summary.sales_order
		? __("Numbers are for the chosen sales order")
		: __("Numbers are for running work orders");

const by_norms = (frm) => is_overview(frm) && frm.__route_view === "norms";

const view_html = (frm) => {
	const button = (view, label) =>
		`<button class="btn btn-xs ${
			(frm.__route_view || "orders") === view ? "btn-primary" : "btn-default"
		} re-view" data-view="${view}">${label}</button>`;
	return norm_boms(frm).length
		? `<div class="btn-group">${button("orders", __("By Work Orders"))}${button(
				"norms",
				__("By Norms")
		  )}</div>`
		: "";
};

const switch_view = (frm, view) => {
	frm.__route_view = view;
	const bom = frm.__route_norms?.bom || norm_boms(frm)[0];
	return view === "norms" && !frm.__route_norms ? show_norms(frm, bom) : render(frm);
};

const norm_boms = (frm) => context(frm).summary?.boms || bom_names(frm);

const bom_select_html = (frm) =>
	norm_boms(frm).length
		? `<select class="form-control input-xs re-bom">
			${by_norms(frm) ? "" : `<option value="">${__("Norms: hidden")}</option>`}
			${norm_boms(frm)
				.map(
					(bom) =>
						`<option value="${re_esc(bom)}" ${
							frm.__route_norms?.bom === bom ? "selected" : ""
						}>${__("Norms: {0}", [re_esc(bom)])}</option>`
				)
				.join("")}
		</select>`
		: "";

const show_norms = (frm, bom) =>
	(bom
		? frappe.xcall("erpnext.manufacturing.flow.overview.norms", { route: frm.doc.name, bom })
		: Promise.resolve(null)
	).then((rows) => {
		frm.__route_norms = rows ? { bom, rows } : null;
		return load_checklists(frm).then(() => render(frm));
	});

const form_buttons_html = (frm) => {
	if (!frm.__route_tree) return "";
	const unsaved = frm.is_new() || frm.is_dirty();
	const own = frm.is_new() ? [] : Object.keys(frm.custom_buttons || {});
	return `<div class="re-form-buttons">
		<b>${re_esc(frm.doc.route_name || __("New Process Route"))}</b>
		${unsaved ? `<span class="indicator-pill orange">${__("Not Saved")}</span>` : ""}
		${own
			.map(
				(label) =>
					`<button class="btn btn-sm btn-default re-form-button" data-label="${re_esc(label)}" ${
						unsaved ? `disabled title="${re_esc(__("Save the route first"))}"` : ""
					}>${re_esc(label)}</button>`
			)
			.join("")}
		<button class="btn btn-sm btn-primary re-save" ${unsaved ? "" : "disabled"}>${__("Save")}</button>
	</div>`;
};

const close_on_escape = (e) => {
	const frm = window.cur_frm;
	if (e.key !== "Escape" || frm?.doctype !== "Process Route" || !frm.__route_tree) return;
	if (!document.querySelector(".modal.show")) toggle_tree(frm, false);
};

const toolbar_html = (frm) => {
	const overview = is_overview(frm);
	const tab = (mode, label, active) =>
		`<button class="btn btn-sm ${
			active ? "btn-primary" : "btn-default"
		} re-mode" data-mode="${mode}">${label}</button>`;
	return `<div class="re-toolbar">
		<div class="btn-group">
			${context(frm).summary ? tab("overview", __("Overview"), overview) : ""}
			${tab("settings", __("Process Settings"), !overview)}
		</div>
		${
			overview
				? `${view_html(frm)}${
						by_norms(frm) ? bom_select_html(frm) : order_select_html(frm)
				  }<span class="text-muted small">${
						by_norms(frm) ? __("Norm per unit") : chosen_note(context(frm).summary)
				  }</span>`
				: `${
						frm.is_new() ? "" : bom_select_html(frm)
				  }<button class="btn btn-sm btn-default re-add-branch">${__("Add Branch")}</button>
				${extract_button(frm)}
				${
					bom_names(frm).length
						? `<button class="btn btn-sm btn-default re-fill">${__(
								"Take Stages from BOM"
						  )}</button>`
						: ""
				}`
		}
		${
			tier_rows(frm).length
				? `<button class="btn btn-sm btn-default re-tiers-switch">${
						tiers_off() ? __("Show Tiers") : __("Hide Tiers")
				  }</button>`
				: ""
		}
		${
			all_stages(frm).length || frm.__route_tree
				? `<button class="btn btn-sm btn-default re-tree"><i class="fa fa-sitemap"></i> ${
						frm.__route_tree ? __("Close the Tree") : __("Whole Tree")
				  }</button>${zoom_html(frm)}`
				: ""
		}
		${
			suggested(frm).length
				? `<button class="btn btn-sm btn-default re-suggest"><i class="fa fa-lightbulb-o"></i> ${__(
						"Bills that also fit: {0}",
						[suggested(frm).length]
				  )}</button>`
				: ""
		}
		${form_buttons_html(frm)}
	</div>`;
};

const zoom_of = (root) => parseFloat(root.style.zoom || 1) || 1;
const box_in = (el, root) => {
	const r = el.getBoundingClientRect();
	const o = root.getBoundingClientRect();
	const z = zoom_of(root);
	return {
		left: (r.left - o.left) / z,
		right: (r.right - o.left) / z,
		top: (r.top - o.top) / z,
		bottom: (r.bottom - o.top) / z,
		width: r.width / z,
		height: r.height / z,
	};
};
const top_in = (el, root) => box_in(el, root).top;
const bottom_in = (el, root) => box_in(el, root).bottom;

const column_el = (root, name) =>
	[...root.querySelectorAll(".re-column")].find((el) => el.dataset.branch === name);
const card_el = (root, operation) =>
	[...root.querySelectorAll(".re-card")].find((el) => el.dataset.operation === operation);

const lower_targets = (frm, root, target, seen = []) => {
	if (seen.includes(target)) return;
	const inner = sources(frm, target).filter((src) => column_el(root, src.name));
	inner.forEach((src) => lower_targets(frm, root, src.name, [...seen, target]));
	const gaps = target_keys(frm, target).map((key) => {
		const feeding = inner.filter((src) => src.merge === key);
		const card = card_el(root, key);
		if (!feeding.length || !card) return 0;
		return (
			Math.max(...feeding.map((src) => bottom_in(column_el(root, src.name), root))) +
			JOIN_GAP -
			top_in(card, root) -
			JOIN_ENTRY
		);
	});
	const gap = Math.max(0, ...gaps);
	if (gap) column_el(root, target).style.marginTop = `${gap}px`;
};

const join_path = (root, from, to) => {
	const a = box_in(from, root);
	const b = box_in(to, root);
	const x = a.left + a.width / 2;
	const y = a.bottom;
	const left = a.left < b.left;
	const end = left ? b.left - 6 : b.right + 6;
	const mid = b.top + Math.min(JOIN_ENTRY, b.height / 2);
	return `<path d="M ${x} ${y} V ${mid - 10} Q ${x} ${mid} ${
		x + (left ? 10 : -10)
	} ${mid} H ${end}" marker-end="url(#re-arrow)"/>`;
};

const tier_path = (root, from, to, lane) => {
	const a = box_in(from, root);
	const b = box_in(to, root);
	const column = box_in(to.closest(".re-column"), root);
	const x = a.left + a.width / 2;
	const left = x < column.left + column.width / 2;
	const side = left ? column.left - 10 - lane * 6 : column.right + 10 + lane * 6;
	const row = to.closest(".re-own");
	const turn = (row ? box_in(row, root).top : column.top) - 14 - lane * 6;
	const end = left ? b.left - 6 : b.right + 6;
	const mid = b.top + Math.min(JOIN_ENTRY, b.height / 2);
	return `<path d="M ${x} ${a.bottom} V ${turn} H ${side} V ${mid} H ${end}" marker-end="url(#re-arrow)"/>`;
};

const tier_paths = (frm, root) => {
	const links = tier_links(frm)
		.map((link) => [column_el(root, link.name), card_el(root, link.merge)])
		.filter(([from, to]) => from && to)
		.map(([from, to]) => {
			const column = to.closest(".re-column");
			const a = from.getBoundingClientRect();
			const c = column.getBoundingClientRect();
			return {
				from,
				to,
				lane_key: `${column.dataset.branch}|${a.left + a.width / 2 < c.left + c.width / 2}`,
			};
		});
	return links.map((link, i) =>
		tier_path(
			root,
			link.from,
			link.to,
			links.slice(0, i).filter((other) => other.lane_key === link.lane_key).length
		)
	);
};

const draw_joins = (frm, root) => {
	root.querySelectorAll(".re-joins").forEach((el) => el.remove());
	const paths = [
		...visible_columns(frm)
			.flatMap((target) =>
				sources(frm, target).map((src) => [column_el(root, src.name), card_el(root, src.merge)])
			)
			.filter(([from, to]) => from && to)
			.map(([from, to]) => join_path(root, from, to)),
		...tier_paths(frm, root),
	];
	if (!paths.length) return;
	root.insertAdjacentHTML(
		"beforeend",
		`<svg class="re-joins" width="${root.scrollWidth}" height="${
			root.scrollHeight
		}"><defs><marker id="re-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z"/></marker></defs>${paths.join(
			""
		)}</svg>`
	);
};

const fit_zoom = (root) => {
	root.style.zoom = "";
	const scroll = root.closest(".re-scroll");
	return Math.max(
		MIN_ZOOM,
		Math.min(1, scroll.clientWidth / root.scrollWidth, scroll.clientHeight / root.scrollHeight)
	);
};

const apply_zoom = (frm, root) => {
	if (!frm.__route_tree) {
		root.style.zoom = "";
		return;
	}
	frm.__route_zoom = frm.__route_zoom === "fit" ? fit_zoom(root) : frm.__route_zoom || 1;
	root.style.zoom = frm.__route_zoom;
	root.closest(".route-editor")
		.querySelector(".re-zoom-value")
		?.replaceChildren(`${Math.round(frm.__route_zoom * 100)}%`);
};

const clear_margins = (root) =>
	root.querySelectorAll(".re-card, .re-column").forEach((el) => (el.style.marginTop = ""));

const lay_out = (frm, root) => {
	if (!root || !root.offsetParent) return;
	clear_margins(root);
	const fitting = frm.__route_tree && frm.__route_zoom === "fit";
	if (fitting) {
		root.style.zoom = "";
		lower_targets(frm, root, MAIN);
	}
	apply_zoom(frm, root);
	clear_margins(root);
	lower_targets(frm, root, MAIN);
	const scroll = root.closest(".re-scroll");
	const spare = Math.min(
		scroll.clientHeight / scroll.scrollHeight,
		scroll.clientWidth / scroll.scrollWidth
	);
	if (fitting && spare < 1 && frm.__route_zoom > MIN_ZOOM) {
		frm.__route_zoom = Math.max(MIN_ZOOM, frm.__route_zoom * spare * 0.99);
		apply_zoom(frm, root);
		clear_margins(root);
		lower_targets(frm, root, MAIN);
	}
	draw_joins(frm, root);
};

const dropped = (frm, root) => {
	place_stages(
		frm,
		Object.fromEntries(
			[...root.querySelectorAll(".re-column:not(.re-tier)")].map((column) => [
				column.dataset.branch,
				[...column.querySelectorAll(".re-card")].map((card) => card.dataset.name),
			])
		)
	);
	changed(frm);
};

const bind_settings = (frm, $root) => {
	const stage_at = (el) =>
		all_stages(frm).find((s) => s.name === $(el).closest(".re-card").attr("data-name"));
	const branch_of = (el) => $(el).closest(".re-column").attr("data-branch");
	$root.find(".re-column:not(.re-tier) .re-card").on("click", (e) => {
		if ($(e.target).closest(".re-pick, .re-hook, .re-add-hook, .re-more, .re-checklist").length) return;
		edit_stage(frm, branch_of(e.currentTarget), stage_at(e.currentTarget));
	});
	$root.find(".re-pick").on("change", (e) => {
		toggle_pick(frm, stage_at(e.currentTarget));
		render(frm);
	});
	$root.find(".re-hook").on("click", (e) => {
		const hook = frm.doc.stage_hooks.find((h) => h.name === $(e.currentTarget).attr("data-hook"));
		edit_hook(frm, hook.operation, hook);
	});
	$root
		.find(".re-add-hook:not(.re-checklist)")
		.on("click", (e) => edit_hook(frm, $(e.currentTarget).attr("data-operation")));
	$root.find(".re-add-stage").on("click", (e) => edit_stage(frm, branch_of(e.currentTarget)));
	$root.find(".re-column:not(.re-tier) .re-head").on("click", (e) => {
		const row = branch_row(frm, branch_of(e.currentTarget));
		if (row) edit_branch(frm, row);
	});
	window.Sortable &&
		$root.find(".re-column:not(.re-tier) .re-cards").each((_i, el) => {
			new window.Sortable(el, {
				group: "stages",
				draggable: ".re-card",
				animation: 150,
				onEnd: () => dropped(frm, $root[0]),
			});
		});
};

const toggle_tree = (frm, open) => {
	frm.__route_tree = open;
	frm.__route_zoom = open ? "fit" : 1;
	render(frm);
};

const switch_tiers = (frm) => {
	localStorage.setItem(TIERS_OFF, tiers_off() ? "0" : "1");
	toggle_tree(frm, !!frm.__route_tree);
};

const clamp_zoom = (zoom) => Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoom));

const set_zoom = (frm, zoom) => {
	frm.__route_zoom = zoom === "fit" ? "fit" : clamp_zoom(Math.round(zoom * 20) / 20);
	render(frm);
};

const wheel_zoom = (frm, root, e) => {
	e.preventDefault();
	const scroll = root.closest(".re-scroll");
	const before = parseFloat(frm.__route_zoom) || 1;
	const after = clamp_zoom(before * Math.exp(-e.deltaY * 0.0015));
	const box = scroll.getBoundingClientRect();
	const x = e.clientX - box.left;
	const y = e.clientY - box.top;
	const ratio = after / before;
	frm.__route_zoom = after;
	lay_out(frm, root);
	scroll.scrollLeft = (scroll.scrollLeft + x) * ratio - x;
	scroll.scrollTop = (scroll.scrollTop + y) * ratio - y;
};

const bind_pan = (scroll) => {
	scroll.addEventListener("mousedown", (down) => {
		const busy = "a, button, select, input, textarea, .re-settings .re-column:not(.re-tier) .re-card";
		if (down.button !== 0 || $(down.target).closest(busy).length) return;
		down.preventDefault();
		const start = { x: down.clientX, y: down.clientY, left: scroll.scrollLeft, top: scroll.scrollTop };
		const state = { moved: false };
		const move = (e) => {
			const dx = e.clientX - start.x;
			const dy = e.clientY - start.y;
			state.moved = state.moved || Math.abs(dx) + Math.abs(dy) > 4;
			scroll.scrollLeft = start.left - dx;
			scroll.scrollTop = start.top - dy;
			scroll.classList.toggle("re-panning", state.moved);
		};
		const swallow = (e) => {
			e.stopPropagation();
			e.preventDefault();
		};
		const up = () => {
			document.removeEventListener("mousemove", move);
			document.removeEventListener("mouseup", up);
			scroll.classList.remove("re-panning");
			if (!state.moved) return;
			scroll.addEventListener("click", swallow, { capture: true, once: true });
			setTimeout(() => scroll.removeEventListener("click", swallow, { capture: true }), 0);
		};
		document.addEventListener("mousemove", move);
		document.addEventListener("mouseup", up);
	});
};

const zoom_html = (frm) =>
	frm.__route_tree
		? `<div class="btn-group re-zoom">
			<button class="btn btn-sm btn-default" data-zoom="-">−</button>
			<button class="btn btn-sm btn-default re-zoom-value" data-zoom="1">100%</button>
			<button class="btn btn-sm btn-default" data-zoom="+">+</button>
			<button class="btn btn-sm btn-default" data-zoom="fit">${__("Fit to Screen")}</button>
		</div>`
		: "";

const with_orders = (frm) => is_overview(frm) && !by_norms(frm) && !frm.__route_tree;

const extract_button = (frm) => {
	const count = picked(frm).length;
	return `<button class="btn btn-sm ${count ? "btn-primary" : "btn-default"} re-extract" title="${__(
		"Tick the stages on the cards first"
	)}" ${count ? "" : "disabled"}>${__("Move to a Branch")}${count ? ` (${count})` : ""}</button>`;
};

const render = (frm) => {
	const field = frm.get_field("editor");
	if (!field) return;
	frm.__route_mode = frm.__route_mode || (frm.doc.status === "Active" ? "overview" : "settings");
	frm.__route_doc = frm.doc.name;
	inject_styles();
	const overview = is_overview(frm);
	const before = field.$wrapper.find(".re-scroll")[0];
	const place = before && { left: before.scrollLeft, top: before.scrollTop };
	field.$wrapper.html(`
		<div class="route-editor ${overview ? "re-overview" : "re-settings"} ${frm.__route_tree ? "re-full" : ""}">
			${problems_html(frm)}
			${toolbar_html(frm)}
			<div class="re-scroll"><div class="re-canvas">${tiers_html(frm)}<div class="re-own">${visible_columns(frm)
		.map((name) => column_html(frm, name))
		.join("")}</div></div></div>
			${with_orders(frm) ? orders_html(frm) : ""}
		</div>`);
	const $root = field.$wrapper.find(".re-canvas");
	if (with_orders(frm)) render_orders(frm, field.$wrapper);
	field.$wrapper.find(".re-mode").on("click", (e) => {
		frm.__route_mode = $(e.currentTarget).attr("data-mode");
		return is_overview(frm) ? switch_view(frm, frm.__route_view || "orders") : render(frm);
	});
	field.$wrapper.find(".re-add-branch").on("click", () => edit_branch(frm));
	field.$wrapper.find(".re-extract").on("click", () => extract_branch(frm));
	field.$wrapper.find(".re-order").on("change", (e) => {
		const [kind, name] = ($(e.currentTarget).val() || "").split(/:(.*)/s);
		frm.__route_order = kind === "wo" ? name : null;
		frm.__route_sales_order = kind === "so" ? name : null;
		load_context(frm);
	});
	field.$wrapper.find(".re-bom").on("change", (e) => show_norms(frm, $(e.currentTarget).val()));
	field.$wrapper
		.find(".re-view")
		.on("click", (e) => switch_view(frm, $(e.currentTarget).attr("data-view")));
	field.$wrapper.find(".re-more").on("click", (e) => {
		e.stopPropagation();
		const operation = $(e.currentTarget).attr("data-operation");
		const open = frm.__route_open || [];
		frm.__route_open = open.includes(operation)
			? open.filter((o) => o !== operation)
			: [...open, operation];
		render(frm);
	});
	field.$wrapper.find(".re-suggest").on("click", () => add_suggested(frm));
	field.$wrapper.find(".re-tree").on("click", () => toggle_tree(frm, !frm.__route_tree));
	field.$wrapper.find(".re-tiers-switch").on("click", () => switch_tiers(frm));
	field.$wrapper.find(".re-zoom [data-zoom]").on("click", (e) => {
		const step = $(e.currentTarget).attr("data-zoom");
		const now = parseFloat(frm.__route_zoom) || 1;
		set_zoom(frm, step === "fit" ? "fit" : step === "+" ? now + 0.1 : step === "-" ? now - 0.1 : 1);
	});
	document.addEventListener("keydown", close_on_escape, true);
	field.$wrapper.find(".re-save").on("click", () => frm.save());
	field.$wrapper
		.find(".re-form-button")
		.on("click", (e) => frm.custom_buttons[$(e.currentTarget).attr("data-label")]?.trigger("click"));
	field.$wrapper.find(".re-fill").on("click", () => fill_from_bom(frm));
	hide_steps();
	field.$wrapper
		.find(".re-steps")
		.on("mouseenter", (e) => show_steps(frm, e.currentTarget))
		.on("mouseleave", hide_steps)
		.on("click", (e) => {
			e.stopPropagation();
			show_steps(frm, e.currentTarget);
		});
	field.$wrapper.find(".re-checklist").on("click", (e) => {
		e.stopPropagation();
		edit_checklist(frm, $(e.currentTarget).attr("data-operation"));
	});
	if (!overview) bind_settings(frm, $root);
	if (frm.__route_tree) {
		const scroll = $root[0].closest(".re-scroll");
		scroll.addEventListener("wheel", (e) => wheel_zoom(frm, $root[0], e), { passive: false });
		bind_pan(scroll);
	}
	requestAnimationFrame(() => {
		lay_out(frm, $root[0]);
		const scroll = $root[0].closest(".re-scroll");
		if (place && scroll) Object.assign(scroll, { scrollLeft: place.left, scrollTop: place.top });
	});
};

const inject_styles = () => {
	if (document.getElementById("route-editor-styles")) return;
	$(`<style id="route-editor-styles">
		.route-editor .re-toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
		.route-editor .re-scroll { overflow-x: auto; padding-bottom: 8px; }
		.route-editor .re-canvas { position: relative; display: flex; flex-direction: column; align-items: center; gap: 40px; width: max-content; min-width: 100%; }
		.route-editor .re-own { display: flex; gap: 28px; align-items: flex-start; justify-content: center; }
		.route-editor .re-tiers { display: flex; gap: 36px; align-items: flex-end; justify-content: center; }
		.route-editor .re-subtree { display: flex; flex-direction: column; align-items: center; gap: 40px; }
		.route-editor .re-subtree > .re-column { flex: 0 0 auto; width: 264px; }
		.route-editor .re-subrow { display: flex; gap: 24px; align-items: flex-end; justify-content: center; }
		.route-editor .re-column { flex: 0 0 264px; border-radius: 12px; padding: 10px; background: var(--subtle-fg); }
		.route-editor .re-head { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; padding: 2px 2px 8px; }
		.route-editor .re-head .text-muted { font-size: 12px; }
		.route-editor .re-cards { display: flex; flex-direction: column; gap: 8px; min-height: 24px; }
		.route-editor .re-card { border: 1px solid var(--border-color); border-radius: 10px; padding: 9px 11px; background: var(--card-bg); }
		.route-editor.re-settings .re-card, .route-editor.re-settings .re-column:not([data-branch=""]) .re-head { cursor: pointer; }
		.route-editor.re-settings .re-card:hover { border-color: var(--primary); }
		.route-editor .re-stock { border: 2px solid var(--green-500); }
		.route-editor .re-flag { display: inline-block; font-size: 11px; color: var(--text-on-green); background: var(--bg-green); border-radius: 8px; padding: 1px 8px; margin-top: 4px; }
		.route-editor .re-name { font-weight: 600; }
		.route-editor .re-pick { margin: 0 6px 0 0; vertical-align: middle; }
		.route-editor .re-no { display: inline-block; min-width: 20px; color: var(--text-muted); font-weight: 500; }
		.route-editor .re-line { font-size: 12px; margin-top: 4px; color: var(--text-muted); }
		.route-editor .re-steps { margin-left: 6px; color: var(--text-muted); cursor: help; }
		.route-editor .re-steps:hover { color: var(--primary); }
		.re-steps-tip { position: fixed; z-index: 1050; max-width: 380px; padding: 10px 12px; font-size: 13px; background: var(--card-bg); color: var(--text-color); border: 1px solid var(--border-color); border-radius: 8px; box-shadow: var(--shadow-lg); pointer-events: none; }
		.re-steps-tip ol { margin: 6px 0; padding-left: 20px; }
		.re-steps-tip li { margin-bottom: 3px; }
		.re-steps-title { font-weight: 600; }
		.re-steps-foot { font-size: 11px; color: var(--text-muted); margin-top: 6px; }
		.route-editor .re-checklist { cursor: pointer; }
		.route-editor div.re-checklist { display: block; border-top: 1px dashed var(--border-color); padding-top: 4px; }
		.route-editor div.re-checklist:hover .re-checklist-head { text-decoration: underline; }
		.route-editor .re-checklist-head { color: var(--text-color); font-weight: 600; }
		.route-editor .re-checklist-warn { color: var(--orange-600); }
		.route-editor .re-checklist.re-off { opacity: .6; }
		.route-editor .re-inspect { color: var(--text-on-blue); }
		.route-editor .re-part { display: flex; justify-content: space-between; gap: 8px; }
		.route-editor .re-part b { white-space: nowrap; font-variant-numeric: tabular-nums; }
		.route-editor .re-mark { font-size: 10px; color: var(--text-muted); border: 1px solid var(--border-color); border-radius: 6px; padding: 0 4px; margin-left: 4px; white-space: nowrap; }
		.route-editor .re-short, .route-editor .re-short b { color: var(--text-on-red); }
		.route-editor .re-hook { display: block; width: 100%; text-align: left; border: 0; border-radius: 6px; background: var(--bg-purple); color: var(--text-on-purple); font-size: 12px; padding: 3px 8px; margin-top: 4px; }
		.route-editor .re-hook span { opacity: 0.75; }
		.route-editor .re-hook span::after { content: " →"; }
		.route-editor .re-add-hook { display: block; text-align: left; border: 0; background: none; color: var(--text-muted); font-size: 12px; padding: 4px 0 0; }
		.route-editor .re-add-stage { margin-top: 8px; }
		.route-editor .re-counts { display: flex; flex-wrap: wrap; gap: 4px; }
		.route-editor .re-count { display: inline-block; font-size: 12px; border-radius: 8px; padding: 1px 8px; margin-top: 4px; background: var(--bg-gray); color: var(--text-on-gray); }
		.route-editor .re-now { background: var(--bg-blue); color: var(--text-on-blue); }
		.route-editor .re-ok { background: var(--bg-green); color: var(--text-on-green); }
		.route-editor .re-bad { background: var(--bg-orange); color: var(--text-on-orange); }
		.route-editor .re-branch-sum { padding: 6px 4px 0; font-size: 12px; }
		.route-editor .re-joins { position: absolute; inset: 0; pointer-events: none; }
		.route-editor .re-tier { background: transparent; border: 1px dashed var(--gray-400); }
		.route-editor .re-tier .re-head a { font-size: 12px; white-space: nowrap; }
		.route-editor .re-tier-sum { font-size: 12px; color: var(--text-muted); padding: 0 2px 6px; }
		.route-editor .re-tier-more { margin-top: 8px; }
		.route-editor.re-full { position: fixed; inset: 0; z-index: 1050; background: var(--bg-color); overflow: hidden; padding: 16px 24px; display: flex; flex-direction: column; }
		.route-editor.re-full .re-scroll { flex: 1; min-height: 0; overflow: auto; cursor: grab; user-select: none; }
		.route-editor .re-form-buttons { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-left: auto; }
		.route-editor.re-full .re-scroll.re-panning { cursor: grabbing; }
		.route-editor .re-joins path { fill: none; stroke: var(--gray-500); stroke-width: 2; }
		.route-editor .re-joins marker path { fill: var(--gray-500); stroke: none; }
		.route-editor .re-orders { margin-top: 20px; }
		.route-editor .re-done { margin-top: 16px; }
		.route-editor .re-done summary { cursor: pointer; font-weight: 600; margin-bottom: 8px; }
		.route-editor .re-order, .route-editor .re-bom { width: auto; max-width: 360px; }
		.route-editor .re-more { border: 0; background: none; color: var(--text-muted); font-size: 12px; padding: 2px 0 0; text-decoration: underline dotted; }
		.route-editor .re-norms { border-top: 1px dashed var(--border-color); margin-top: 6px; padding-top: 2px; }
		.route-editor .re-norms-head { font-size: 11px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.03em; margin-top: 4px; }
		.route-editor .re-hook-no { font-style: normal; font-weight: 600; margin-right: 6px; opacity: 0.75; }
		.route-editor .re-empty { color: var(--text-muted); padding: 12px 0; }
	</style>`).appendTo("head");
};

frappe.ui.form.on("Process Route", {
	refresh(frm) {
		if (frappe.route_options?.work_order || frappe.route_options?.sales_order) {
			frm.__route_order = frappe.route_options.work_order || null;
			frm.__route_sales_order = frappe.route_options.sales_order || null;
			frm.__route_mode = "overview";
			frm.__route_view = "orders";
			frappe.route_options = null;
		}
		render(frm);
		load_context(frm);
		frm.set_query("bom", "boms", () => ({
			filters: {
				docstatus: 1,
				is_active: 1,
				with_operations: 1,
				...(frm.doc.company && { company: frm.doc.company }),
			},
		}));
		if (frm.is_new()) return;
		if (frm.doc.status !== "Active") {
			frm.add_custom_button(__("Activate"), () => {
				route_action(frm, "activate");
			});
		}
		if (frm.doc.status === "Active") {
			frm.add_custom_button(__("Archive"), () => {
				route_action(frm, "archive");
			});
		}
		frm.add_custom_button(__("New Version"), () => {
			route_action(frm, "new_version");
		});
	},
	form_buttons_changed(frm) {
		if (frm.__route_tree) render(frm);
	},
	onload(frm) {
		frm.__route_mode = null;
		frm.__route = null;
		frm.__route_order = null;
		frm.__route_sales_order = null;
		frm.__route_norms = null;
		frm.__route_checklists = null;
		frm.__route_view = null;
		frm.__route_tree = !!frm.__route_tree && frm.__route_doc === frm.doc.name;
		frm.__route_doc = frm.doc.name;
		frm.__route_open = [];
	},
});

frappe.ui.form.on("Process Route BOM", {
	bom(frm) {
		load_context(frm).then(() => {
			const empty = !all_stages(frm).some((s) => s.operation);
			if (!bom_names(frm).length || !empty) return;
			drop_rows(frm, "stages", (s) => !s.operation);
			fill_from_bom(frm);
		});
	},
	boms_remove: load_context,
});
