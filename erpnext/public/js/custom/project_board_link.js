frappe.ui.form.on("Project", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(
			__("Project Board"),
			() => frappe.set_route("project-board", frm.doc.name),
			__("View")
		);
	},
});

frappe.ui.form.on("Task", {
	// A new task starts with the Billable mark of its project.
	async project(frm) {
		if (!frm.is_new() || !frm.doc.project) return;
		const r = await frappe.db.get_value("Project", frm.doc.project, "custom_is_billable");
		frm.set_value("custom_is_billable", cint(r.message && r.message.custom_is_billable));
	},
	// Awaiting Info and Blocked hold the whole task: ask why, the task then shows as paused.
	status(frm) {
		const hold = ["Awaiting Info", "Blocked"].includes(frm.doc.status);
		frm.toggle_display(["custom_hold_reason", "custom_hold_comment"], hold);
		frm.toggle_reqd("custom_hold_comment", hold);
	},
	refresh(frm) {
		frm.toggle_display(["custom_hold_reason", "custom_hold_comment"], false);
		frm.toggle_reqd("custom_hold_comment", false);
		if (frm.is_new()) return;
		if (frm.doc.project) {
			frm.add_custom_button(__("Project Board"), () =>
				frappe.set_route("project-board", frm.doc.project, { task: frm.doc.name })
			);
		}
		render_work(frm);
	},
});

async function render_work(frm) {
	const field = frm.fields_dict.custom_work_html;
	if (!field || !erpnext.task_work) return;
	const name = frm.doc.name;
	const state = await erpnext.task_work.load(name);
	if (frm.doc.name !== name) return;
	field.$wrapper.html(`<div class="tw-form-controls" style="margin-bottom:10px"></div>
		<div class="tw-form-table"></div>`);
	const closed = ["Completed", "Cancelled"].includes(frm.doc.status);
	const draw = (s) => {
		if (!closed || s.working_since)
			erpnext.task_work.controls(field.$wrapper.find(".tw-form-controls"), name, s, () =>
				frm.reload_doc()
			);
		erpnext.task_work.table(field.$wrapper.find(".tw-form-table"), s);
	};
	draw(state);
	if (!closed || state.working_since) {
		const label = state.working_since ? __("Pause work") : __("Start work");
		frm.add_custom_button(label, () =>
			field.$wrapper.find(`[data-tw="${state.working_since ? "pause" : "start"}"]`).trigger("click")
		);
	}
}
