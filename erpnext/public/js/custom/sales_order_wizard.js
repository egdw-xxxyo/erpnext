(() => {
	const entry_modes = new WeakMap();
	const saving = new WeakSet();
	const checkpoint_method = "erpnext.selling.doctype.sales_order.order_setup.save_wizard_step";

	function activate(tab) {
		if (!tab.is_active()) tab.set_active();
	}

	function can_submit(frm) {
		return (
			!frm.is_new() &&
			!Number(frm.doc.docstatus) &&
			!frm.save_disabled &&
			frm.has_perm("submit") &&
			frappe.model.is_submittable(frm.doctype) &&
			!frm.toolbar.has_workflow()
		);
	}

	async function save_step(frm, next_step, button) {
		const doc = frm.doc;
		if (saving.has(doc) || frappe.ui.form.is_saving) return;
		const name = frm.docname;
		saving.add(doc);
		button.prop("disabled", true);
		try {
			frappe.validated = true;
			await frm.script_manager.trigger("validate");
			await frm.script_manager.trigger("before_save");
			if (!frappe.validated || frm.doc !== doc) return;

			const response = await frappe.call({
				method: checkpoint_method,
				type: "POST",
				args: { doc, next_step },
				freeze: true,
				freeze_message: __("Saving draft"),
			});
			const saved = response.docs?.[0];
			const [route, doctype, docname] = frappe.get_route();
			if (!saved || route !== "Form" || doctype !== frm.doctype || docname !== name) return;
			if (saved.name !== name) {
				frappe.ui.form.remove_old_form_route();
				await frappe.set_route("Form", frm.doctype, saved.name);
			} else {
				await frm.reload_doc();
			}
		} finally {
			saving.delete(doc);
			button.prop("disabled", false);
		}
	}

	function apply(frm, enabled) {
		const doc = frm.doc;
		const wrapper = $(frm.wrapper);
		const items = frm.get_field("items");
		const recipients = frm.get_field("update_recipients");
		const address = frm.get_field("contact_person");
		const steps = [
			{ tab: items?.tab, label: __("Customer and Dates") },
			{ tab: recipients?.tab, label: __("Update Recipients") },
			{ tab: items?.tab, label: __("Items") },
			{ tab: address?.tab, label: __("Address & Contact") },
		];
		const heading = frm.body.children(".procurement-form-header");
		const saved_step = Number(doc.order_wizard_step) || 0;
		const step = saved_step || 1;
		const last_step = steps.length;
		const show =
			enabled &&
			!!heading.length &&
			steps.every(({ tab }) => tab) &&
			!!steps[step - 1] &&
			!Number(doc.docstatus) &&
			frm.has_perm(frm.is_new() ? "create" : "write");
		const guided = show && (entry_modes.get(doc) ?? (frm.is_new() || Boolean(saved_step)));
		wrapper.toggleClass("sales-order-wizard-active", guided);
		wrapper.toggleClass("sales-order-wizard-checkpoint", guided && step < last_step);
		items?.tab?.wrapper.toggleClass("sales-order-wizard-customer-step", guided && step === 1);
		items?.tab?.wrapper.toggleClass("sales-order-wizard-items-step", guided && step === 3);
		heading.find(".sales-order-entry-mode").remove();
		frm.body.find(".sales-order-wizard").remove();
		erpnext.sales_order_packing.apply(frm, enabled && !guided);
		if (!show) return;

		const mode = $('<div class="sales-order-entry-mode" role="group">')
			.attr("aria-label", __("Order Entry Mode"))
			.appendTo(heading.find(".procurement-form-meta"));
		for (const [key, label] of [
			[true, __("Guided Entry")],
			[false, __("Full Form")],
		]) {
			$('<button type="button" class="btn btn-sm btn-default">')
				.attr("aria-pressed", key === guided)
				.text(label)
				.on("click", () => {
					if (key === guided || saving.has(doc)) return;
					entry_modes.set(doc, key);
					apply(frm, true);
					heading
						.find('.sales-order-entry-mode [aria-pressed="true"]')[0]
						?.focus({ preventScroll: true });
				})
				.appendTo(mode);
		}
		if (!guided) return;

		const { tab, label } = steps[step - 1];
		activate(tab);
		const bar = $('<nav class="sales-order-wizard">')
			.attr("aria-label", __("Guided Entry"))
			.appendTo(tab.wrapper);
		const previous = $('<div class="sales-order-wizard-previous">').appendTo(bar);
		const content = $('<div class="sales-order-wizard-step">').appendTo(bar);
		$('<div class="text-muted">')
			.text(__("Step {0} of {1}", [step, last_step]))
			.appendTo(content);
		$("<strong>").text(label).appendTo(content);
		const following = $('<div class="sales-order-wizard-next">').appendTo(bar);
		if (step > 1) {
			const back = $('<button type="button" class="btn btn-sm btn-default">')
				.append(frappe.utils.icon("chevron-left", "sm"), document.createTextNode(__("Previous Step")))
				.appendTo(previous);
			back.on("click", () => save_step(frm, step - 1, back));
		}
		if (step < last_step) {
			const next = $('<button type="button" class="btn btn-sm btn-default">')
				.append(document.createTextNode(__("Next Step")), frappe.utils.icon("chevron-right", "sm"))
				.appendTo(following);
			next.on("click", () => save_step(frm, step + 1, next));
		} else if (can_submit(frm)) {
			const submit = $('<button type="button" class="btn btn-sm btn-default">')
				.append(document.createTextNode(__("Submit")), frappe.utils.icon("check", "sm"))
				.appendTo(following);
			submit.on("click", () => {
				if (frm.doc !== doc || saving.has(doc) || frappe.ui.form.is_saving || !can_submit(frm))
					return;
				submit.prop("disabled", true);
				frm.savesubmit(submit[0]).catch((error) => {
					submit.prop("disabled", false);
					console.error(error);
				});
			});
		}
	}

	erpnext.sales_order_wizard = { apply };
})();
