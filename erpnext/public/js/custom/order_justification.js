(() => {
	const fieldname = "custom_order_justification";
	const section = "custom_order_justification_section";
	const authors = "custom_order_justification_authors";
	const inherited = "custom_order_justification_inherited";
	const editable_states = ["Draft", "Чернетка", "Потребує доопрацювання"];
	const pending_references = new WeakMap();

	function refresh(frm) {
		const field = frm.get_field(fieldname);
		if (!field) return;
		const { doc } = frm;
		const applies =
			(doc.doctype !== "Material Request" || doc.material_request_type === "Purchase") &&
			(doc.doctype !== "Payment Request" ||
				doc.payment_request_type === "Outward" ||
				doc.reference_doctype === "Purchase Invoice");
		const locked =
			Number(doc.docstatus) !== 0 ||
			(Boolean(doc.workflow_state) && !editable_states.includes(doc.workflow_state));
		frm.toggle_display([section, fieldname], applies);
		frm.toggle_enable(fieldname, applies && !locked && !Number(doc[inherited]));
		frm.toggle_reqd(fieldname, applies && !locked && !Number(doc[inherited]));

		field.$wrapper.children(".order-justification-author").remove();
		if (
			!applies ||
			!doc[fieldname] ||
			!doc[authors] ||
			field.get_status() === "None" ||
			Number(field.df.mask)
		)
			return;
		const names = Object.values(JSON.parse(doc[authors]));
		if (names.length) {
			$('<div class="order-justification-author text-muted small">')
				.text(__("Justification entered by {0}", [names.join(", ")]))
				.appendTo(field.$wrapper);
		}
	}

	async function inherit_from_invoice(frm) {
		if (!frm.get_field(fieldname)) return;
		const { doc } = frm;
		const invoice = doc.reference_doctype === "Purchase Invoice" && doc.reference_name;
		const company = doc.company;
		const request = Symbol();
		pending_references.set(doc, request);
		if (invoice && company) {
			const values = await frappe.xcall(
				"erpnext.buying.order_justification.get_invoice_justification",
				{ invoice, company }
			);
			if (frm.doc !== doc || pending_references.get(doc) !== request) return;
			if (values?.[fieldname]) {
				await frm.set_value(values);
				refresh(frm);
				return;
			}
		}
		if (Number(doc[inherited]))
			await frm.set_value({ [fieldname]: null, [authors]: null, [inherited]: 0 });
		refresh(frm);
	}

	for (const doctype of [
		"Material Request",
		"Consolidated Purchase Order",
		"Purchase Invoice",
		"Payment Request",
	]) {
		frappe.ui.form.on(doctype, { refresh, after_workflow_action: refresh });
	}
	frappe.ui.form.on("Material Request", { material_request_type: refresh });
	frappe.ui.form.on("Payment Request", {
		payment_request_type: refresh,
		reference_doctype: inherit_from_invoice,
		reference_name: inherit_from_invoice,
		company: inherit_from_invoice,
	});
})();
