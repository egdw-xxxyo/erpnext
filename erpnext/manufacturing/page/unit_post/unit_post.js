const UP_API = "erpnext.manufacturing.flow.post";
const UP_WORKPLACE_KEY = "unit_post_workplace";

const up_esc = (value) =>
	frappe.utils.escape_html(value === null || value === undefined ? "" : String(value));

const up_store = {
	get: (key) => {
		try {
			return localStorage.getItem(key);
		} catch (e) {
			return null;
		}
	},
	set: (key, value) => {
		try {
			localStorage.setItem(key, value);
		} catch (e) {
			return null;
		}
	},
};

const up_call = (method, args) =>
	frappe.call({ method: `${UP_API}.${method}`, args, freeze: true }).then((r) => r.message);

const up_camera = (on_code) =>
	new frappe.ui.Scanner({
		dialog: true,
		multiple: false,
		on_scan: (result) => on_code((result?.decodedText || "").trim()),
	});

const up_pill = (status, label) => {
	const color =
		{
			"In Work": "orange",
			"Under Repair": "yellow",
			Manufactured: "blue",
			Completed: "green",
			Scrapped: "red",
			Free: "gray",
			Ready: "cyan",
			Merged: "blue",
		}[status] || "gray";
	return `<span class="indicator-pill ${color}">${up_esc(label || status)}</span>`;
};

frappe.pages["unit-post"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Unit Stage"), single_column: true });
	wrapper.unit_post = new UnitPost(page);
};

frappe.pages["unit-post"].on_page_show = (wrapper) => wrapper.unit_post?.load();

class UnitPost {
	constructor(page) {
		this.page = page;
		this.ctx = null;
		this.unit = null;
		this.$body = $(`<div class="unit-post"></div>`).appendTo(page.main);
		this.workplace_field = page.add_field({
			fieldname: "workplace",
			label: __("Workplace"),
			fieldtype: "Select",
			change: () => this.set_workplace(this.workplace_field.get_value()),
		});
		page.set_secondary_action(__("End Shift"), () => this.end_shift(), "fa fa-sign-out");
		this.inject_styles();
	}

	get workplace() {
		return this.workplace_field.get_value();
	}

	load() {
		return up_call("context").then((ctx) => {
			this.ctx = ctx;
			const saved = up_store.get(UP_WORKPLACE_KEY);
			const workplace = ctx.workplaces.includes(saved) ? saved : ctx.workplaces[0] || "";
			this.workplace_field.df.options = ["", ...ctx.workplaces].join("\n");
			this.workplace_field.refresh();
			this.workplace_field.set_value(workplace);
			this.render();
		});
	}

	set_workplace(workplace) {
		up_store.set(UP_WORKPLACE_KEY, workplace || "");
		this.unit = null;
		this.render();
	}

	render() {
		const ctx = this.ctx || {};
		const shift = ctx.shift
			? __("Shift since {0} on {1}", [
					frappe.datetime.str_to_user(ctx.shift.started_on),
					ctx.shift.workplace,
			  ])
			: __("No open shift");
		this.$body.html(`
			<div class="up-head">
				${erpnext.entity.employee(
					{ employee: ctx.employee, employee_name: ctx.employee_name, sub: shift },
					{ size: 32 }
				)}
			</div>
			${this.workplace ? this.scan_html() : `<div class="up-empty">${__("Choose your workplace")}</div>`}
			<div class="up-recent"></div>
			<div class="up-card"></div>
		`);
		this.bind_scan();
		this.workplace && this.load_recent();
		this.unit && this.render_card();
	}

	scan_html() {
		return `
			<div class="up-scan">
				<input class="form-control up-code" placeholder="${__(
					"Scan or type the unit or its serial number"
				)}" autocomplete="off">
				<button class="btn btn-default up-camera" title="${__("Camera")}"><i class="fa fa-camera"></i></button>
				<button class="btn btn-primary up-find">${__("Open")}</button>
			</div>
			<button class="btn btn-default btn-sm up-new"><i class="fa fa-plus"></i> ${__("New Unit")}</button>
		`;
	}

	bind_scan() {
		const $code = this.$body.find(".up-code");
		const open = (code) => code && this.open(code);
		$code.on("keydown", (e) => {
			if (e.key === "Enter") open($code.val().trim());
		});
		this.$body.find(".up-find").on("click", () => open($code.val().trim()));
		this.$body.find(".up-camera").on("click", () => up_camera(open));
		this.$body.find(".up-new").on("click", () => this.new_unit());
		$code.trigger("focus");
	}

	load_recent() {
		up_call("recent", { workplace: this.workplace }).then((rows) => {
			this.$body
				.find(".up-recent")
				.html(
					(rows || [])
						.map(
							(row) =>
								`<button class="btn btn-xs btn-default up-chip" data-unit="${up_esc(
									row.name
								)}">${up_esc(row.name)} · ${up_esc(row.note)}</button>`
						)
						.join("")
				);
			this.$body.find(".up-chip").on("click", (e) => this.open($(e.currentTarget).data("unit")));
		});
	}

	open(code) {
		return up_call("lookup", { code, workplace: this.workplace }).then((unit) => this.show(unit));
	}

	show(unit) {
		this.unit = unit;
		(unit?.notes || []).forEach((note) => frappe.show_alert({ message: note, indicator: "blue" }, 7));
		this.render_card();
		this.$body.find(".up-code").val("");
	}

	act(method, args) {
		return up_call(method, { unit: this.unit.name, workplace: this.workplace, ...args }).then((unit) => {
			this.show(unit);
			this.load_recent();
			return unit;
		});
	}

	pick_work_order(title) {
		return up_call("work_orders", { workplace: this.workplace }).then(
			(orders) =>
				new Promise((resolve) => {
					if (!orders?.length) {
						frappe.msgprint(__("No running Work Orders start on this workplace"));
						return;
					}
					const dialog = new frappe.ui.Dialog({
						title,
						fields: [
							{
								fieldname: "work_order",
								fieldtype: "Select",
								label: __("Work Order"),
								reqd: 1,
								options: orders.map((o) => ({
									value: o.name,
									label: `${o.name} · ${o.item_name || o.production_item} (${
										o.produced_qty
									}/${o.qty})`,
								})),
								default: orders[0].name,
							},
						],
						primary_action_label: __("Start"),
						primary_action: ({ work_order }) => {
							dialog.hide();
							resolve(orders.find((o) => o.name === work_order));
						},
					});
					dialog.show();
				})
		);
	}

	pick_workstation(title, needed = true, load = []) {
		if (!needed) return Promise.resolve({ workstation: null, components: [] });
		const load_field = load.length
			? [
					{
						fieldname: "components",
						fieldtype: "Small Text",
						label: __("Load before the machine"),
						description: __("Scan each serial number, batch or item, one per line: {0}", [
							load.map((r) => `${r.item_code} × ${r.qty} ${r.uom || ""}`).join(", "),
						]),
						reqd: 1,
					},
			  ]
			: [];
		return up_call("workstations", { workplace: this.workplace }).then(
			(names) =>
				new Promise((resolve) => {
					const dialog = new frappe.ui.Dialog({
						title,
						fields: [
							...load_field,
							{
								fieldname: "workstation",
								fieldtype: "Autocomplete",
								label: __("Machine", null, "Production Unit"),
								description: __("Scan the machine barcode or choose it"),
								reqd: 1,
								options: names || [],
							},
						],
						primary_action_label: __("OK"),
						primary_action: ({ workstation, components }) => {
							dialog.hide();
							resolve({
								workstation,
								components: (components || "")
									.split("\n")
									.map((c) => c.trim())
									.filter(Boolean),
							});
						},
					});
					dialog.show();
				})
		);
	}

	new_unit() {
		this.pick_work_order(__("New Unit")).then((order) =>
			this.pick_workstation(__("Machine for the stage"), order.machine, order.load).then(
				({ workstation, components }) =>
					up_call("new_unit", {
						work_order: order.name,
						workplace: this.workplace,
						workstation,
						components: JSON.stringify(components),
					}).then((unit) => this.show(unit))
			)
		);
	}

	begin() {
		const start = (work_order, { workstation, components }) =>
			up_call("begin", {
				code: this.unit.name,
				workplace: this.workplace,
				work_order,
				workstation,
				components: JSON.stringify(components),
			}).then((unit) => {
				this.show(unit);
				this.load_recent();
			});
		return this.unit.status === "Free"
			? this.pick_work_order(__("Start Unit")).then((order) =>
					this.pick_workstation(__("Machine for the stage"), order.machine, order.load).then(
						(picked) => start(order.name, picked)
					)
			  )
			: this.pick_workstation(
					__("Machine for the stage"),
					this.unit.due?.machine,
					this.unit.due?.load || []
			  ).then((picked) => start(null, picked));
	}

	render_card() {
		const u = this.unit;
		const $card = this.$body.find(".up-card");
		if (!u) return $card.empty();
		$card.html(`
			<div class="up-box">
				<div class="up-title">
					<a href="/app/production-unit/${encodeURIComponent(u.name)}" class="up-name">${up_esc(u.name)}</a>
					${up_pill(u.status, u.status_label)}
				</div>
				${u.item_code ? erpnext.entity.item({ item_code: u.item_code, item_name: u.item_name }, { size: 24 }) : ""}
				<div class="up-meta">
					${u.serial_no ? `<span><i class="fa fa-barcode"></i> ${up_esc(u.serial_no)}</span>` : ""}
					${u.work_order ? `<span><i class="fa fa-file-text-o"></i> ${up_esc(u.work_order)}</span>` : ""}
					${
						u.was_repaired
							? `<span class="text-warning"><i class="fa fa-wrench"></i> ${__(
									"Was under repair"
							  )}</span>`
							: ""
					}
				</div>
				${this.state_html(u)}
				${
					u.undo
						? `<button class="btn btn-default btn-sm up-undo"><i class="fa fa-undo"></i> ${__(
								"Reopen stage {0}",
								[up_esc(u.undo)]
						  )}</button>`
						: ""
				}
			</div>
			${u.open && u.open_here ? this.stage_html(u.open) : ""}
			${this.history_html(u.history)}
		`);
		this.bind_card($card);
	}

	state_html(u) {
		if (u.open && !u.open_here) {
			return `<div class="up-note">${__("Stage {0} is in progress on workplace {1}", [
				u.open.stage_no,
				up_esc(u.open.workplace),
			])}</div>`;
		}
		if (u.open) return "";
		if (u.status === "Under Repair") {
			return `<div class="up-note"><i class="fa fa-wrench"></i> ${__(
				"The unit waits for a repair decision on its card"
			)}${u.repair_note ? `<br>${up_esc(u.repair_note)}` : ""}</div>`;
		}
		if (u.status === "Merged") {
			return `<div class="up-note">${__("This part is installed in unit {0}", [
				up_esc(u.merged_into),
			])}</div>`;
		}
		if (u.status === "Ready") {
			return `<div class="up-note">${__(
				"The part is ready: scan it where it joins the product"
			)}</div>`;
		}
		if (u.status === "Free") {
			return `<button class="btn btn-primary up-begin">${__("Start Unit")}</button>`;
		}
		if (!u.due) return "";
		if (!u.due.here) {
			return `<div class="up-note">${__("Due for stage {0} ({1}) on another workplace", [
				u.due.stage_no,
				up_esc(u.due.stage_name),
			])}</div>`;
		}
		return `<button class="btn btn-primary up-begin">${__("Start stage {0}: {1}", [
			u.due.stage_no,
			up_esc(u.due.stage_name),
		])}</button>`;
	}

	stage_html(s) {
		const inspection = s.quality_inspection;
		return `
			<div class="up-box up-stage">
				<div class="up-title">
					<b>${__("Stage {0}: {1}", [s.stage_no, up_esc(s.stage_name)])}</b>
					<span class="text-muted">${__("Attempt {0}", [s.attempt])}</span>
				</div>
				${s.instructions ? `<div class="up-instructions">${up_esc(s.instructions)}</div>` : ""}
				${s.requirements.length || s.parts.length || s.missing_parts.length ? this.components_html(s) : ""}
				${s.readings.length ? this.readings_html(s, inspection) : ""}
				${
					s.inspection_required && s.inspection === "Device" && !inspection
						? `<div class="up-note"><i class="fa fa-tachometer"></i> ${__(
								"Measure the unit with the device"
						  )}</div>`
						: ""
				}
				${s.workstation ? `<div class="up-note"><i class="fa fa-cog"></i> ${up_esc(s.workstation)}</div>` : ""}
				${this.actions_html()}
			</div>
		`;
	}

	components_html(s) {
		const done = (r) => r.installed >= r.required;
		return `
			<div class="up-section">${__("Components")}</div>
			${s.requirements
				.map(
					(r) => `<div class="up-req ${done(r) ? "up-ok" : ""}">
						<i class="fa ${done(r) ? "fa-check-circle" : "fa-circle-o"}"></i>
						${erpnext.entity.item({ item_code: r.item_code, item_name: r.item_name }, { size: 20 })}
						<span class="up-count">${r.installed} / ${r.required} ${up_esc(r.uom || "")}</span>
					</div>`
				)
				.join("")}
			${s.missing_parts
				.map(
					(name) =>
						`<div class="up-req"><i class="fa fa-circle-o"></i> ${up_esc(
							name
						)} <span class="up-count">${__("scan its number")}</span></div>`
				)
				.join("")}
			${s.parts
				.map(
					(p) => `<div class="up-req up-ok"><i class="fa fa-check-circle"></i> ${up_esc(
						p.branch
					)} · ${up_esc(p.name)}
						<button class="btn btn-xs btn-default up-take-out" data-part="${up_esc(p.name)}" title="${__(
						"Remove"
					)}"><i class="fa fa-times"></i></button></div>`
				)
				.join("")}
			<div class="up-scan">
				<input class="form-control up-component" placeholder="${__(
					"Scan a serial number, batch or item"
				)}" autocomplete="off">
				<input type="number" step="any" inputmode="decimal" class="form-control up-qty" placeholder="${__("Qty")}">
				<button class="btn btn-default up-component-camera"><i class="fa fa-camera"></i></button>
				<button class="btn btn-default up-install">${__("Install")}</button>
			</div>
			${s.installed
				.map(
					(c) => `<div class="up-installed">
						<span>${up_esc(c.item_code)} ${up_esc(c.serial_no || c.batch_no || "")} × ${c.qty} ${up_esc(
						c.uom || ""
					)}</span>
						${
							c.removable
								? `<button class="btn btn-xs btn-default up-remove" data-row="${up_esc(
										c.row
								  )}" title="${__("Remove")}"><i class="fa fa-times"></i></button>`
								: ""
						}
					</div>`
				)
				.join("")}
		`;
	}

	readings_html(s, inspection) {
		const limits = (r) =>
			r.numeric
				? [
						r.min_value || r.min_value === 0 ? `≥ ${r.min_value}` : "",
						r.max_value ? `≤ ${r.max_value}` : "",
				  ]
						.filter(Boolean)
						.join(" ")
				: r.value || "";
		return `
			<div class="up-section">${__("Measurement")}
				${
					inspection
						? `<a href="/app/quality-inspection/${encodeURIComponent(inspection.name)}">${up_pill(
								inspection.status === "Accepted" ? "Completed" : "Scrapped",
								__(inspection.status)
						  )}</a>`
						: ""
				}
			</div>
			${s.readings
				.map(
					(r) => `<label class="up-label">${up_esc(
						r.specification
					)} <span class="text-muted">${up_esc(limits(r))}</span></label>
					<input class="form-control up-reading" data-spec="${up_esc(r.specification)}" ${
						r.numeric ? 'type="number" step="any" inputmode="decimal"' : ""
					}>`
				)
				.join("")}
			<div class="up-row">
				<button class="btn btn-default btn-sm up-attach"><i class="fa fa-paperclip"></i> ${__("Attach File")}</button>
				<span class="up-files text-muted"></span>
				<button class="btn btn-default up-measure">${__("Save Measurement")}</button>
			</div>
		`;
	}

	actions_html() {
		return `
			<div class="up-actions">
				<button class="btn btn-success up-pass"><i class="fa fa-check"></i> ${__("Passed")}</button>
				${this.repair_html()}
				${this.unit.open?.can_cancel ? `<button class="btn btn-default up-cancel">${__("Cancel")}</button>` : ""}
			</div>
		`;
	}

	repair_html() {
		return `${
			this.unit.open?.can_repair
				? `<button class="btn btn-warning up-repair"><i class="fa fa-wrench"></i> ${__(
						"Send to Repair"
				  )}</button>`
				: ""
		}${(this.unit.open?.buttons || [])
			.map(
				(b) =>
					`<button class="btn ${
						b.style === "Problem" ? "btn-danger" : "btn-default"
					} up-button" data-button="${up_esc(b.name)}">${up_esc(b.name)}</button>`
			)
			.join("")}`;
	}

	history_html(history) {
		if (!history?.length) return "";
		return `
			<div class="up-box">
				<div class="up-section">${__("History")}</div>
				${history
					.map(
						(h) => `<div class="up-history">
							<span class="up-step">${h.stage_no}</span>
							<div class="up-history-main">
								<div>${up_esc(h.stage_name)} · ${up_esc(h.result_label)}${
							h.attempt > 1 ? ` · ${__("attempt {0}", [h.attempt])}` : ""
						}</div>
								<div class="text-muted small">${frappe.datetime.str_to_user(h.finished_on)}${
							h.reason ? ` · ${up_esc(h.reason)}` : ""
						}${
							h.started_by_name ? ` · ${up_esc(__("started by {0}", [h.started_by_name]))}` : ""
						}</div>
							</div>
							${erpnext.entity.employee({ employee: h.employee, employee_name: h.employee_name }, { size: 20 })}
						</div>`
					)
					.join("")}
			</div>
		`;
	}

	bind_card($card) {
		this.files = [];
		$card.find(".up-begin").on("click", () => this.begin());
		$card.find(".up-pass").on("click", () => this.finish("Passed"));
		$card.find(".up-repair").on("click", () => this.send_to_repair());
		$card
			.find(".up-undo")
			.on("click", () =>
				frappe.confirm(__("Reopen stage {0}?", [up_esc(this.unit.undo)]), () =>
					this.act("reopen", {})
				)
			);
		$card.find(".up-button").on("click", (e) => this.press(e.currentTarget.dataset.button));
		$card
			.find(".up-cancel")
			.on("click", () =>
				frappe.confirm(__("Cancel the stage in progress?"), () => this.act("cancel", {}))
			);
		const install = (code) =>
			code &&
			this.act("bind", { code, qty: $card.find(".up-qty").val() || null }).then(() =>
				this.$body.find(".up-component").trigger("focus")
			);
		const $component = $card.find(".up-component");
		$component.on("keydown", (e) => {
			if (e.key === "Enter") install($component.val().trim());
		});
		$card.find(".up-install").on("click", () => install($component.val().trim()));
		$card.find(".up-component-camera").on("click", () => up_camera(install));
		$card
			.find(".up-remove")
			.on("click", (e) => this.act("unbind", { component_row: $(e.currentTarget).data("row") }));
		$card
			.find(".up-take-out")
			.on("click", (e) => this.act("take_out", { part: $(e.currentTarget).data("part") }));
		$card.find(".up-measure").on("click", () => this.measure($card));
		$card.find(".up-attach").on(
			"click",
			() =>
				new frappe.ui.FileUploader({
					folder: "Home/Attachments",
					make_attachments_public: false,
					on_success: (file) => {
						this.files = [...this.files, file.file_url];
						$card.find(".up-files").text(__("{0} files", [this.files.length]));
					},
				})
		);
		$component.length ? $component.trigger("focus") : null;
	}

	measure($card) {
		const values = Object.fromEntries(
			$card
				.find(".up-reading")
				.toArray()
				.map((el) => [$(el).data("spec"), $(el).val()])
		);
		return this.act("measure_stage", {
			values: JSON.stringify(values),
			files: JSON.stringify(this.files),
		});
	}

	finish(result, extra = {}) {
		return this.act("finish", { result, ...extra });
	}

	send_to_repair() {
		const reasons = this.unit.open.repair_reasons || [];
		frappe.prompt(
			[
				{
					fieldname: "repair_reason",
					fieldtype: "Select",
					label: __("Repair Reason"),
					options: ["", ...reasons].join("\n"),
				},
				{ fieldname: "comment", fieldtype: "Small Text", label: __("Comment") },
			],
			(values) => {
				if (!values.repair_reason && !(values.comment || "").trim()) {
					frappe.throw(__("Choose the reason or write a comment"));
				}
				this.finish("Repair", values);
			},
			__("Send unit {0} to repair", [up_esc(this.unit.name)]),
			__("Send to Repair")
		);
	}

	button_fields(button) {
		const quantity = {
			fieldname: "qty",
			fieldtype: "Float",
			label: up_esc(button.quantity_label),
			default: button.suggested,
			reqd: 1,
		};
		return {
			Quantity: [quantity],
			Part: [
				{
					fieldname: "part",
					fieldtype: "Autocomplete",
					label: __("Part", null, "Unit Post"),
					options: this.unit.open.part_choices
						.filter((row) => !row.scan)
						.map((row) => ({ value: row.item_code, label: row.item_name || row.item_code })),
					description: __("Choose a part or enter its serial number or batch"),
					ignore_validation: 1,
					reqd: 1,
				},
				quantity,
			],
			Reason: [
				{
					fieldname: "reason",
					fieldtype: "Select",
					label: __("Repair Reason"),
					options: ["", ...(this.unit.open.repair_reasons || [])].join("\n"),
				},
				{ fieldname: "comment", fieldtype: "Small Text", label: __("Comment") },
			],
		}[button.asks];
	}

	press(name) {
		const button = this.unit.open.buttons.find((b) => b.name === name);
		const go = (values = {}) => this.act("press", { button: name, ...values });
		if (!button.asks) return button.confirm ? frappe.confirm(up_esc(button.confirm), () => go()) : go();
		return frappe.prompt(
			[
				{
					fieldtype: "HTML",
					options: `<p class="text-muted">${up_esc(button.prompt)}</p>`,
				},
				...this.button_fields(button),
			],
			go,
			up_esc(button.name),
			up_esc(button.confirm_label)
		);
	}

	end_shift() {
		frappe.confirm(__("Close your shift?"), () =>
			up_call("end_shift").then((shift) => {
				frappe.msgprint(
					shift
						? __("Shift closed: {0} units, {1} passed, {2} sent to repair", [
								shift.units,
								shift.passed,
								shift.repaired,
						  ])
						: __("No open shift")
				);
				this.load();
			})
		);
	}

	inject_styles() {
		if (document.getElementById("unit-post-styles")) return;
		$(`<style id="unit-post-styles">
			.unit-post { max-width: 720px; margin: 0 auto; padding: 8px 12px 40px; }
			.unit-post .up-head { margin-bottom: 12px; }
			.unit-post .up-scan { display: flex; gap: 6px; margin: 8px 0; }
			.unit-post .up-scan .up-qty { max-width: 90px; }
			.unit-post .up-box { border: 1px solid var(--border-color); border-radius: 10px; padding: 12px; margin: 12px 0; background: var(--card-bg); }
			.unit-post .up-title { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
			.unit-post .up-name { font-size: 1.3em; font-weight: 600; }
			.unit-post .up-meta { display: flex; flex-wrap: wrap; gap: 12px; margin: 8px 0; color: var(--text-muted); }
			.unit-post .up-note, .unit-post .up-empty { padding: 10px; border-radius: 8px; background: var(--subtle-fg); margin: 8px 0; }
			.unit-post .up-instructions { white-space: pre-wrap; padding: 8px; border-left: 3px solid var(--primary); margin-bottom: 8px; }
			.unit-post .up-section { font-weight: 600; margin: 14px 0 6px; display: flex; gap: 8px; align-items: center; }
			.unit-post .up-req, .unit-post .up-installed, .unit-post .up-history { display: flex; align-items: center; gap: 8px; padding: 4px 0; }
			.unit-post .up-req .up-count { margin-left: auto; font-variant-numeric: tabular-nums; }
			.unit-post .up-req.up-ok i { color: var(--green-500); }
			.unit-post .up-installed { justify-content: space-between; color: var(--text-muted); }
			.unit-post .up-label { display: block; margin: 8px 0 4px; }
			.unit-post .up-row { display: flex; gap: 8px; align-items: center; margin-top: 8px; flex-wrap: wrap; }
			.unit-post .up-row .up-measure { margin-left: auto; }
			.unit-post .up-actions { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; margin-top: 16px; }
			.unit-post .up-actions .btn { padding: 12px 8px; font-size: 1.05em; }
			.unit-post .up-pass { grid-column: 1 / -1; }
			.unit-post .up-recent { display: flex; flex-wrap: wrap; gap: 6px; }
			.unit-post .up-step { min-width: 26px; height: 26px; border-radius: 13px; background: var(--subtle-fg); text-align: center; line-height: 26px; font-weight: 600; }
			.unit-post .up-history-main { flex: 1; }
		</style>`).appendTo("head");
	}
}
