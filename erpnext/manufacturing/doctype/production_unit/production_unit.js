const REPAIR_METHOD = "erpnext.manufacturing.flow.repairs";

const repair_note_field = (frm) => ({
	fieldname: "note",
	fieldtype: "Small Text",
	label: __("Repair Description"),
	default: frm.doc.repair_note,
	reqd: 1,
});

const decide_repair = (frm, method, args) =>
	frappe
		.call({
			method: `${REPAIR_METHOD}.${method}`,
			args: { unit_name: frm.doc.name, ...args },
			freeze: true,
		})
		.then(() => frm.reload_doc());

const return_to_stage = (frm) =>
	frappe.xcall(`${REPAIR_METHOD}.stages`, { unit_name: frm.doc.name }).then((options) =>
		frappe.prompt(
			[
				{
					fieldname: "stage_no",
					fieldtype: "Select",
					label: __("Return to Stage"),
					options: [{ value: "", label: "" }, ...options],
					reqd: 1,
				},
				repair_note_field(frm),
			],
			(values) => decide_repair(frm, "return_to_stage", values),
			__("Return to Stage"),
			__("Return")
		)
	);

const salvage_label = (c) =>
	[
		`${c.item_name || c.item_code}`,
		c.serial_no || c.batch_no || "",
		`× ${c.qty} ${c.uom || ""}`,
		c.to ? `→ ${c.to}` : "",
	]
		.filter(Boolean)
		.map(frappe.utils.escape_html)
		.join(" · ");

const salvage_field = (salvageable) =>
	salvageable.length
		? [
				{
					fieldname: "keep",
					fieldtype: "MultiCheck",
					label: __("Survived: return to stock"),
					columns: 1,
					options: salvageable.map((c) => ({ label: salvage_label(c), value: c.name })),
					description: __(
						"Tick the components that survived: they go back to the warehouse they came from. Everything else is written off. Remove surviving parts first with Remove Part."
					),
				},
		  ]
		: [];

const scrap_unit = (frm) =>
	frappe.xcall(`${REPAIR_METHOD}.salvageable`, { unit_name: frm.doc.name }).then((salvageable) =>
		frappe.prompt(
			[
				repair_note_field(frm),
				...salvage_field(salvageable),
				{
					fieldtype: "HTML",
					options: `<div class="text-muted small">${__(
						"The unit is closed and its components are written off. This cannot be undone here."
					)}</div>`,
				},
			],
			(values) => decide_repair(frm, "scrap", { note: values.note, keep: values.keep || [] }),
			__("Scrap Unit"),
			__("Scrap Unit")
		)
	);

const detach_part = (frm) =>
	frappe.prompt(
		[
			{
				fieldname: "part",
				fieldtype: "Select",
				label: __("Part"),
				options: [{ value: "", label: "" }, ...frm.__parts],
				reqd: 1,
			},
			repair_note_field(frm),
		],
		(values) => decide_repair(frm, "detach_part", values),
		__("Remove Part"),
		__("Remove")
	);

const offer_detach = (frm) =>
	frappe.xcall(`${REPAIR_METHOD}.unit_parts`, { unit_name: frm.doc.name }).then((parts) => {
		frm.__parts = parts;
		if (parts.length && !frm.doc.stock_entry) {
			frm.add_custom_button(__("Remove Part"), () => detach_part(frm));
		}
	});

const genealogy_esc = (value) =>
	frappe.utils.escape_html(value === null || value === undefined ? "" : String(value));

const genealogy_stage = (c) =>
	genealogy_esc([__("stage {0}", [c.stage_no]), c.stage_name].filter(Boolean).join(": "));

const genealogy_component = (c) => `
	<li>
		${erpnext.entity.item({ item_code: c.item_code, item_name: c.item_name }, { size: 18 })}
		<span class="text-muted">${genealogy_esc(c.serial_no || c.batch_no || "")} × ${c.qty} ${genealogy_esc(
	c.uom || ""
)} · ${genealogy_stage(c)}</span>
		${
			c.returned
				? `<span class="indicator-pill green">${genealogy_esc(
						__("Returned to {0}", [c.returned_to])
				  )}</span>`
				: ""
		}
		${c.unit ? genealogy_tree(c.unit) : ""}
	</li>`;

const genealogy_unfit = (c) => `
	<li>
		${erpnext.entity.item({ item_code: c.item_code, item_name: c.item_name }, { size: 18 })}
		<span class="text-muted">${genealogy_esc(c.serial_no || c.batch_no || "")} × ${c.qty} ${genealogy_esc(
	c.uom || ""
)}</span>
		<span class="indicator-pill red">${genealogy_esc(
			__("Unfit at {0}: {1}", [c.stage_name, c.employee_name || "-"])
		)}</span>
	</li>`;

const genealogy_tree = (node) => `
	<ul class="unit-genealogy">
		<li>
			<a href="/app/production-unit/${encodeURIComponent(node.name)}"><b>${genealogy_esc(node.name)}</b></a>
			${genealogy_esc(node.serial_no || "")} · ${genealogy_esc(__(node.status, null, "Production Unit"))}
			${genealogy_esc(node.branch ? `· ${node.branch}` : "")}
			${(node.parts || []).map(genealogy_tree).join("")}
			<ul>${
				(node.components || []).map(genealogy_component).join("") ||
				`<li class="text-muted">${__("No components")}</li>`
			}${(node.unfit || []).map(genealogy_unfit).join("")}</ul>
		</li>
	</ul>`;

const render_genealogy = (frm) =>
	frappe
		.call({ method: "erpnext.manufacturing.flow.genealogy.unit_tree", args: { unit: frm.doc.name } })
		.then(({ message }) => {
			frm.get_field("genealogy").$wrapper.html(
				`<style>.unit-genealogy ul{padding-left:18px;border-left:1px dashed var(--border-color)} .unit-genealogy li{list-style:none;margin:4px 0}</style>${
					message ? genealogy_tree(message) : ""
				}`
			);
		});

const last_repair = (frm) => [...(frm.doc.stages || [])].reverse().find((row) => row.result === "Repair");

const show_repair_reason = (frm) => {
	const row = frm.doc.status === "Under Repair" && last_repair(frm);
	if (!row) return;
	const esc = frappe.utils.escape_html;
	frm.set_intro(
		[
			__("Sent to repair at stage {0}", [esc(row.stage_name)]),
			row.repair_reason ? `${__("Reason")}: ${esc(row.repair_reason)}` : "",
			row.reason ? `${__("Comment")}: ${esc(row.reason)}` : "",
			row.employee_name ? esc(row.employee_name) : "",
		]
			.filter(Boolean)
			.join(" · "),
		"orange"
	);
};

frappe.ui.form.on("Production Unit", {
	refresh(frm) {
		show_repair_reason(frm);
		if (!frm.is_new()) {
			render_genealogy(frm);
			frm.add_custom_button(__("Unit Genealogy"), () =>
				frappe.set_route("query-report", "Unit Genealogy", { code: frm.doc.name })
			);
		}
		if (frm.doc.status === "Under Repair" && frm.doc.__onload?.can_return) {
			frm.add_custom_button(__("Return to Stage"), () => return_to_stage(frm)).addClass("btn-primary");
			offer_detach(frm);
			frm.add_custom_button(__("Scrap Unit"), () => scrap_unit(frm)).addClass("btn-danger");
		}
	},
});
