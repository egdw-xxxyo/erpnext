frappe.listview_settings["Consolidated Purchase Order"] = {
	hide_name_filter: true,
	custom_filter_configs: [
		{ fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company") },
		{
			fieldname: "request_initiator_user",
			fieldtype: "Link",
			options: "User",
			label: __("Initiator User"),
		},
		{
			fieldname: "current_assignees",
			fieldtype: "Data",
			condition: "like",
			label: __("Current Assignee"),
		},
		{
			doctype: "Consolidated Purchase Order Item",
			fieldname: "supplier",
			fieldtype: "Link",
			options: "Supplier",
			label: __("Supplier"),
		},
		{
			doctype: "Consolidated Purchase Order Item",
			fieldname: "item_name",
			fieldtype: "Data",
			condition: "like",
			label: __("Nomenclature"),
		},
	],
	add_fields: [
		"request_initiator_user",
		"custom_has_delivery_note",
		"custom_delivery_note_supplier_count",
		"custom_delivery_note_supplier_total",
		"payment_receipts_progress",
		"payment_receipt_count",
		"payment_invoice_count",
		"procurement_completion_status",
		"grand_total",
		"currency",
	],
	onload(listview) {
		erpnext.buying.apply_procurement_work_queue_filters(listview, {
			participants_field: "procurement_participants",
			completion_field: "procurement_completion_status",
			completion_values: ["Завершено", "Скасовано"],
		});
	},
	async refresh(listview) {
		const cells = listview.$result.find(".cpo-list-initiator[data-user]");
		const users = [...new Set(cells.toArray().map((cell) => cell.dataset.user))].filter(
			(user) => !frappe.boot.user_info?.[user]?.fullname
		);
		if (!users.length) return;
		const profiles = await frappe.xcall("frappe.desk.form.load.get_user_info_for_viewers", { users });
		frappe.update_user_info(profiles);
		for (const cell of cells.toArray()) {
			cell.textContent = frappe.user_info(cell.dataset.user).fullname;
		}
	},
	formatters: {
		request_initiator_user(value) {
			if (!value) return "—";
			const escape = frappe.utils.escape_html;
			return `<span class="cpo-list-initiator" data-user="${escape(value)}">${escape(
				frappe.boot.user_info?.[value]?.fullname || "—"
			)}</span>`;
		},
		custom_has_delivery_note(value, df, doc) {
			const attached = cint(doc.custom_delivery_note_supplier_count);
			const total = cint(doc.custom_delivery_note_supplier_total);
			const partial = attached > 0 && attached < total;
			const color = partial ? "yellow" : attached ? "green" : "gray";
			const label = partial
				? `${__("Partially attached")} (${attached}/${total})`
				: attached
				? __("Attached")
				: __("Not attached");
			return `<span class="indicator-pill ${color}">${frappe.utils.escape_html(label)}</span>`;
		},
		procurement_completion_status(value) {
			return erpnext.buying.format_procurement_status(value);
		},
		payment_receipts_progress(value, df, doc) {
			const paid = Math.max(0, cint(doc.payment_receipt_count));
			const total = Math.max(0, cint(doc.payment_invoice_count));
			const percent = total ? Math.min(100, (paid / total) * 100) : 0;
			const progress = `${paid}/${total}`;
			return `<div title="${__("Payment")}: ${frappe.utils.escape_html(
				progress
			)}" style="display:inline-flex;align-items:center;width:96px;min-width:96px;text-align:left">
				<div style="position:relative;height:18px;width:96px;border-radius:999px;background:var(--subtle-fg);overflow:hidden">
					<div style="height:100%;width:${percent}%;background:var(--green-500);border-radius:999px"></div>
					<span style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;white-space:nowrap;color:var(--text-color);font-size:var(--text-xs);font-weight:500;font-variant-numeric:tabular-nums">${frappe.utils.escape_html(
						progress
					)}</span>
				</div>
			</div>`;
		},
	},
};
