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
	refresh(frm) {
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
