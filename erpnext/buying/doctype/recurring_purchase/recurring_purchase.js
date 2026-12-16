const recurringPurchaseMethod = "erpnext.buying.doctype.recurring_purchase.recurring_purchase.";
const recurringPurchaseOverviews = new WeakMap();
const recurringPurchaseSuppliers = new WeakMap();
const recurringPurchaseVat = new WeakMap();

frappe.ui.form.on("Recurring Purchase", {
	setup(frm) {
		frm.set_query("supplier", () => ({ filters: { disabled: 0 } }));
		frm.set_query("item_code", "items", () => ({ filters: { disabled: 0, is_purchase_item: 1 } }));
		frm.set_query("warehouse", "items", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
	},
	async company(frm) {
		if (!frm.doc.company) return;
		const result = await frappe.db.get_value("Company", frm.doc.company, "default_currency");
		await frm.set_value("currency", result.message.default_currency);
		await frm.set_value("conversion_rate", 1);
		await frm.set_value("taxes_and_charges", "");
	},
	supplier(frm) {
		recurringPurchaseSuppliers.delete(frm.doc);
		if (recurring_purchase_modern_view(frm)) render_recurring_details(frm);
		return render_recurring_vat(frm);
	},
	currency: render_recurring_vat,
	refresh(frm) {
		const editable =
			!frm.doc.docstatus &&
			["Чернетка", "Потребує доопрацювання"].includes(frm.doc.workflow_state || "Чернетка");
		for (const field of [
			"title",
			"supplier",
			"company",
			"currency",
			"conversion_rate",
			"valid_from",
			"valid_until",
			"contract_file",
			"items",
			"taxes_and_charges",
			"notes",
		]) {
			frm.set_df_property(field, "read_only", !editable);
		}
		if (frm.doc.docstatus === 1 && frm.doc.workflow_state === "Проведено") {
			const today = frappe.datetime.get_today();
			if (today >= frm.doc.valid_from && today <= frm.doc.valid_until) {
				if (frappe.session.user === "Administrator" || frappe.user_roles.includes("Закупівельник")) {
					frm.add_custom_button(
						__("Purchase Invoice"),
						() =>
							frappe.model.open_mapped_doc({
								method: recurringPurchaseMethod + "make_purchase_invoice",
								frm,
							}),
						__("Create")
					);
				}
			} else {
				frm.set_intro(
					__(
						"The recurring purchase is outside its validity period. New invoices are unavailable."
					),
					"orange"
				);
			}
		}
		frm.set_df_property(
			"items",
			"description",
			__(
				"Final prices include 20% VAT for VAT payers. Quantities and prices are defaults, not periodic limits."
			)
		);
		render_recurring_vat(frm);
		render_recurring_purchase(frm);
	},
	render_recurring_purchase_view,
	before_workflow_action(frm) {
		if (
			![
				"Погодити за всіх CEO",
				"Повернути на доопрацювання",
				"Відхилити",
				"Відкликати на доопрацювання",
			].includes(frm.selected_workflow_action)
		)
			return;
		frappe.dom.unfreeze();
		return new Promise((resolve, reject) => {
			let confirmed = false;
			const dialog = new frappe.ui.Dialog({
				title: __("Reason"),
				fields: [{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 }],
				primary_action_label: __("Confirm"),
				primary_action(values) {
					if (!values.reason.trim()) return;
					confirmed = true;
					frm.doc.workflow_action_reason = values.reason.trim();
					dialog.hide();
					resolve();
				},
			});
			dialog.$wrapper.on("hidden.bs.modal", () => {
				if (!confirmed) {
					frm.selected_workflow_action = null;
					reject();
				}
			});
			dialog.show();
		});
	},
});

async function render_recurring_purchase(frm) {
	const doc = frm.doc;
	if (frm.is_new()) {
		render_recurring_purchase_view(frm);
		return;
	}
	const request = { data: recurringPurchaseOverviews.get(doc)?.data, loading: true };
	recurringPurchaseOverviews.set(doc, request);
	render_recurring_purchase_view(frm);
	try {
		const response = await frappe.call({
			method: recurringPurchaseMethod + "get_overview",
			args: { name: doc.name },
		});
		request.data = response.message;
	} finally {
		request.loading = false;
		if (frm.doc === doc && recurringPurchaseOverviews.get(doc) === request) {
			render_recurring_purchase_view(frm);
		}
	}
}

function recurring_purchase_modern_view(frm) {
	return frm.wrapper?.classList.contains("procurement-form-ui");
}

function render_recurring_purchase_view(frm) {
	const overview = recurringPurchaseOverviews.get(frm.doc);
	const data = overview?.data || {
		invoices: [],
		votes: [],
		approvers: [],
		users: {},
		submitted_by: frm.doc.submitted_by,
	};
	render_recurring_route(frm, data, Boolean(overview?.data));
	render_recurring_invoices(frm, data, overview);
	render_recurring_details(frm);
	const vat = recurringPurchaseVat.get(frm.doc);
	if (vat) render_recurring_vat_totals(frm, vat);
}

function recurring_card_fact(label, value) {
	return `<div><dt>${frappe.utils.escape_html(label)}</dt><dd>${value}</dd></div>`;
}

function render_recurring_details(frm) {
	const body = frm.layout.sections_dict.details_section.body;
	body.children(".rp-details-card, .rp-party-cards").remove();
	const modern = recurring_purchase_modern_view(frm);
	const title = frm.get_field("title");
	const title_status = title.get_status();
	title.$wrapper.toggleClass(
		"rp-card-field",
		Boolean(
			modern &&
				!Number(title.df.mask) &&
				(title_status === "Write" || (frm.doc.title && title_status === "Read"))
		)
	);
	const facts = [];
	const supplier_field = frm.get_field("supplier");
	const supplier_status = supplier_field.get_status();
	const show_supplier = Boolean(
		modern && frm.doc.supplier && !Number(supplier_field.df.mask) && supplier_status !== "None"
	);
	supplier_field.$wrapper.toggleClass("rp-card-field", show_supplier && supplier_status === "Read");
	for (const fieldname of ["company", "currency", "valid_from", "valid_until"]) {
		const field = frm.get_field(fieldname);
		const value = frm.doc[fieldname];
		const summarize = modern && value && !field.df.mask && field.get_status() === "Read";
		field.$wrapper.toggleClass("rp-card-field", Boolean(summarize));
		if (!summarize) continue;
		let formatted = frappe.utils.escape_html(value);
		if (field.df.fieldtype === "Date") {
			formatted = frappe.utils.escape_html(frappe.datetime.str_to_user(value));
		} else if (fieldname === "company") {
			formatted = erpnext.entity.doc_link({ doctype: field.df.options, name: value });
		}
		facts.push(recurring_card_fact(__(field.df.label), formatted));
	}
	if (facts.length) {
		body.prepend(
			`<article class="procurement-created-card rp-details-card"><dl>${facts.join("")}</dl></article>`
		);
	}
	if (show_supplier) {
		const selection = load_recurring_supplier(frm);
		body.append(`<div class="rp-party-cards">${render_recurring_supplier_cards(selection)}</div>`);
	}
}

function load_recurring_supplier(frm) {
	const doc = frm.doc;
	const supplier = doc.supplier;
	const current = recurringPurchaseSuppliers.get(doc);
	if (current?.supplier === supplier) return current;

	const selection = { supplier };
	recurringPurchaseSuppliers.set(doc, selection);
	Promise.allSettled([
		frappe.db.get_value("Supplier", supplier, [
			"supplier_name",
			"supplier_type",
			"tax_id",
			"edrpou",
			"custom_is_vat_payer",
			"image",
		]),
		frappe.xcall(
			"erpnext.buying.doctype.consolidated_purchase_order.consolidated_purchase_order.get_supplier_contacts",
			{ suppliers: [supplier] }
		),
	]).then(([details, contacts]) => {
		if (frm.doc !== doc || doc.supplier !== supplier || recurringPurchaseSuppliers.get(doc) !== selection)
			return;
		selection.details = details.status === "fulfilled" ? details.value.message : null;
		selection.contact = contacts.status === "fulfilled" ? contacts.value?.[0] : null;
		if (recurring_purchase_modern_view(frm)) render_recurring_details(frm);
	});
	return selection;
}

function render_recurring_supplier_cards({ supplier, details = {}, contact }) {
	const escape = frappe.utils.escape_html;
	const { supplier_name, supplier_type, image, tax_id, edrpou, custom_is_vat_payer } = details || {};
	const identity = erpnext.entity.html({
		name:
			supplier_name ||
			contact?.supplier_name ||
			frappe.utils.get_link_title("Supplier", supplier) ||
			supplier,
		key: supplier,
		image,
		sub: __("Supplier"),
		route: ["Form", "Supplier", supplier],
	});
	const payer = Number(custom_is_vat_payer);
	const vat =
		custom_is_vat_payer == null
			? ""
			: `<span class="indicator-pill no-indicator-dot ${payer ? "green" : "gray"}">${escape(
					payer ? __("Is a VAT payer") : __("Is not a VAT payer")
			  )}</span>`;
	const facts = [
		[__("Supplier Type"), supplier_type && __(supplier_type)],
		[__("Tax ID"), tax_id],
		[__("EDRPOU Code"), edrpou],
	]
		.filter(([, value]) => value)
		.map(([label, value]) => recurring_card_fact(label, escape(value)))
		.join("");
	let contact_card = "";
	if (contact?.has_contact) {
		contact_card = render_recurring_supplier_contact(contact);
	} else if (contact?.has_contact === false) {
		contact_card = `<article class="procurement-created-card"><span class="text-muted">${escape(
			__("No primary contact")
		)}</span></article>`;
	}
	return `<article class="procurement-created-card">
		<div class="procurement-created-card-heading">${identity}${vat}</div>
		${facts ? `<dl>${facts}</dl>` : ""}
	</article>${contact_card}`;
}

function render_recurring_supplier_contact(contact) {
	const escape = frappe.utils.escape_html;
	const identity = erpnext.entity.html({
		name: contact.full_name || contact.contact || __("Primary Contact"),
		key: contact.contact || contact.supplier,
		image: contact.image,
		sub: [contact.designation, contact.department].filter(Boolean).join(" · ") || __("Contact Person"),
		route: contact.contact ? ["Form", "Contact", contact.contact] : null,
	});
	let number = (contact.phone || "").replace(/\D/g, "");
	if (/^0\d{9}$/.test(number)) number = `38${number}`;
	else if (number.startsWith("00")) number = number.slice(2);
	const can_call = /^[1-9]\d{9,14}$/.test(number);
	const phone = escape(contact.phone || __("Not specified"));
	const email = escape(contact.email || __("Not specified"));
	const actions = [
		[__("Telegram"), "paper-plane", `https://t.me/+${number}`],
		[__("WhatsApp"), "whatsapp", `https://wa.me/${number}`],
		[__("Viber"), "phone", `viber://chat?number=%2B${number}`],
	].map(([label, icon, url]) => {
		const content = `<i class="fa fa-${icon}" aria-hidden="true"></i> ${escape(label)}`;
		return can_call
			? `<a class="btn btn-xs btn-default" href="${url}" target="_blank" rel="noopener noreferrer">${content}</a>`
			: `<button type="button" class="btn btn-xs btn-default" disabled>${content}</button>`;
	});
	return `<article class="procurement-supplier-card">
		<div class="procurement-supplier-heading">${identity}</div>
		<div class="procurement-supplier-details">
			<div><div class="text-muted small mb-1">${__("Phone")}</div>${
		can_call ? `<a href="tel:+${number}">${phone}</a>` : phone
	}</div>
			<div><div class="text-muted small mb-1">${__("Email")}</div>${
		contact.email ? `<a href="mailto:${email}">${email}</a>` : email
	}</div>
		</div>
		<div class="procurement-supplier-actions">${actions.join("")}</div>
	</article>`;
}

function render_recurring_invoices(frm, data, overview) {
	const wrapper = frm.get_field("invoices_html").$wrapper;
	if (!data.invoices.length) {
		const message =
			overview?.loading && !overview.data
				? __("Loading linked invoices…")
				: overview && !overview.data
				? __("Could not load linked invoices.")
				: __("No invoices have been created from this recurring purchase.");
		wrapper.html(`<p class="text-muted">${frappe.utils.escape_html(message)}</p>`);
		return;
	}
	const modern = recurring_purchase_modern_view(frm);
	const escape = frappe.utils.escape_html;
	const labels = [__("Created by"), __("Date"), __("Grand Total"), __("Outstanding Amount")];
	const rows = data.invoices
		.map((row) => {
			const link = erpnext.entity.doc_link({ doctype: "Purchase Invoice", name: row.name });
			const status = recurring_invoice_status(row);
			const values = [
				recurring_user_link(data, row.owner),
				escape(frappe.datetime.str_to_user(row.posting_date)),
				escape(format_currency(row.grand_total, row.currency, 2)),
				row.docstatus === 1 ? escape(format_currency(row.outstanding_amount, row.currency, 2)) : "—",
			];
			if (modern) {
				const facts = values
					.map((value, index) => recurring_card_fact(labels[index], value))
					.join("");
				return `<article class="procurement-created-card">
					<div class="procurement-created-card-heading"><h5 class="procurement-created-card-title">${link}</h5>${status}</div>
					<dl>${facts}</dl>
				</article>`;
			}
			const [owner, date, total, outstanding] = values;
			return `<tr><td>${link}</td><td>${owner}</td><td>${date}</td><td>${status}</td><td>${total}</td><td>${outstanding}</td></tr>`;
		})
		.join("");
	wrapper.html(
		modern
			? `<div class="procurement-created-grid rp-invoices rp-invoice-cards">${rows}</div>`
			: `<div class="table-responsive rp-invoices"><table class="table table-bordered"><thead><tr>
		<th>${__("Purchase Invoice")}</th><th>${labels[0]}</th><th>${labels[1]}</th><th>${__("Status")}</th>
		<th>${labels[2]}</th><th>${labels[3]}</th>
		</tr></thead><tbody>${rows}</tbody></table></div>`
	);
}

frappe.ui.form.on("Recurring Purchase Item", {
	qty: recurring_purchase_row_total,
	rate: recurring_purchase_row_total,
	items_remove: render_recurring_vat,
	rate_excluding_vat(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		return frappe.model.set_value(
			cdt,
			cdn,
			"rate",
			flt(flt(row.rate_excluding_vat) * (frm.__recurring_vat_payer ? 1.2 : 1), precision("rate", row))
		);
	},
});
function recurring_purchase_row_total(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
	return render_recurring_vat(frm);
}

function recurring_user_link(data, id) {
	if (!id) return "";
	return erpnext.entity.doc_link({
		doctype: "User",
		name: id,
		label: data.users[id]?.full_name || frappe.user_info(id)?.fullname || id,
	});
}

function render_recurring_route(frm, data, has_approval_details) {
	const state = frm.doc.workflow_state || "Чернетка";
	const rejected = state === "Відхилено" || frm.doc.docstatus === 2;
	const indexes = {
		Чернетка: 0,
		"Потребує доопрацювання": 0,
		"Перевірка підрозділу": 1,
		"Фінальне погодження": 2,
		Погоджено: 3,
		Проведено: 4,
	};
	const current = rejected ? -1 : indexes[state] ?? 0;
	const escape = frappe.utils.escape_html;
	const stages = [
		[__("Preparation"), __("Buyer"), "edit", [frm.doc.owner || frappe.session.user]],
		[
			__("Department Review"),
			__("Department Head"),
			"review",
			[frm.doc.department_approved_by].filter(Boolean),
		],
		[__("Final Approval"), __("Final Approver"), "check", data.votes],
		[__("Posting"), __("Buyer"), "clipboard", [data.submitted_by].filter(Boolean)],
	];
	const steps = stages
		.map(([title, role, icon, users], index) => {
			const done = !rejected && index < current;
			const active = index === current;
			let actor = users.map((id) => recurring_user_link(data, id)).join(", ");
			if (index === 2 && data.automatic && done) {
				role = __("Approved automatically");
				actor = "";
			} else if (index === 2 && data.department_head)
				role = __("Approved by Department Head on behalf of all CEOs");
			else if (index === 2 && data.administrator) role = __("Approved by Administrator");
			else if (index === 2 && has_approval_details && (done || active))
				role += ` · ${data.votes.length}/${data.approvers.length}`;
			if (!actor && !(index === 2 && data.automatic && done))
				actor = escape(
					active ? __("In progress") : done ? __("User is not recorded") : __("Not completed yet")
				);
			return `<div class="rp-route-segment"><div class="rp-route-step ${
				done ? "is-complete" : active ? "is-current" : "is-pending"
			}">
   <div class="rp-route-icon">${frappe.utils.icon(
		icon,
		"sm"
   )}</div><div class="rp-route-copy"><div class="rp-route-title">${escape(title)}</div>
   <div class="rp-route-role">${escape(
		role
   )}</div><div class="rp-route-actor">${actor}</div></div></div></div>`;
		})
		.join("");
	const color = rejected
		? "red"
		: current >= 3
		? "green"
		: current > 0
		? "yellow"
		: state === "Потребує доопрацювання"
		? "orange"
		: "blue";
	frm.get_field("approval_route_html").$wrapper.html(`<style>
		.rp-route-card{margin:8px 0 18px;padding:14px 16px;border:1px solid var(--border-color);border-radius:var(--border-radius-md);background:var(--card-bg)}
		.rp-route-card .ent-doc,.rp-invoices .ent-doc{background:transparent;padding:0;border-radius:0}
		.rp-route-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:6px}
		.rp-route-heading{font-size:var(--text-md);font-weight:600;color:var(--heading-color)}
		.rp-route-state{max-width:50%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
		.rp-route-origin{margin-bottom:14px;font-size:var(--text-sm);color:var(--text-muted)}
		.rp-route-origin a{font-weight:500}
		.rp-route-scroll{overflow:visible;padding:2px 0 4px}
		.rp-route{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));align-items:start;gap:14px;width:100%;min-width:0}
		.rp-route-segment{min-width:0}
		.rp-route-step{display:flex;align-items:flex-start;gap:9px;width:100%;min-width:0}
		.rp-route-icon{display:flex;align-items:center;justify-content:center;width:34px;height:34px;flex:0 0 34px;border:1px solid var(--border-color);border-radius:50%;color:var(--text-muted);background:var(--control-bg)}
		.rp-route-copy{min-width:0;max-width:none}
		.rp-route-title{font-size:var(--text-sm);font-weight:600;line-height:1.25;color:var(--text-color);white-space:normal}
		.rp-route-role{margin-top:2px;font-size:var(--text-xs);line-height:1.25;color:var(--text-muted);white-space:normal;overflow-wrap:anywhere}
		.rp-route-actor{margin-top:4px;overflow:hidden;text-overflow:ellipsis;font-size:var(--text-xs);line-height:1.2;color:var(--text-color);white-space:nowrap}
		.rp-route-actor a{font-weight:500}
		.rp-route-step.is-complete .rp-route-icon{border-color:var(--green-500);background:var(--green-100);color:var(--green-700)}
		.rp-route-step.is-current .rp-route-icon{border-color:var(--blue-500);background:var(--blue-100);color:var(--blue-700);box-shadow:0 0 0 3px var(--blue-50)}
		.rp-route-step.is-pending{opacity:.5}
		.rp-route-card.is-rework .rp-route-step.is-current .rp-route-icon{border-color:var(--orange-500);background:var(--orange-100);color:var(--orange-700);box-shadow:0 0 0 3px var(--orange-50)}
		.rp-route-card.is-rejected .rp-route-icon{border-color:var(--red-300);color:var(--red-500)}
		@media(max-width:767px){.rp-route-card{padding:12px}.rp-route{grid-template-columns:1fr;gap:14px}}</style>
 <div class="rp-route-card ${
		rejected ? "is-rejected" : state === "Потребує доопрацювання" ? "is-rework" : ""
 }">
  <div class="rp-route-head"><div class="rp-route-heading">${__(
		"Approval Route"
  )}</div><span class="indicator-pill no-indicator-dot ${color} rp-route-state">${escape(state)}</span></div>
  <div class="rp-route-origin"><span class="indicator-pill no-indicator-dot purple"><strong>${__(
		"Recurring Purchase"
  )}</strong></span></div>
  <div class="rp-route-scroll"><div class="rp-route">${steps}</div></div></div>`);
}

function recurring_invoice_status(row) {
	const status = row.docstatus === 2 ? "Cancelled" : row.docstatus === 0 ? "Draft" : row.status;
	const colors = {
		Paid: "green",
		Unpaid: "orange",
		Overdue: "red",
		"Partly Paid": "yellow",
		Cancelled: "red",
		Draft: "red",
		Return: "gray",
		"Debit Note Issued": "gray",
		"Internal Transfer": "darkgrey",
	};
	return `<span class="indicator-pill no-indicator-dot ${
		colors[status] || "gray"
	}">${frappe.utils.escape_html(__(status))}</span>`;
}

async function render_recurring_vat(frm) {
	const doc = frm.doc;
	const supplier = doc.supplier;
	const editable =
		!frm.doc.docstatus &&
		["Чернетка", "Потребує доопрацювання"].includes(frm.doc.workflow_state || "Чернетка");
	const { message: party } = supplier
		? await frappe.db.get_value("Supplier", supplier, "custom_is_vat_payer")
		: { message: {} };
	if (frm.doc !== doc || doc.supplier !== supplier) return;
	const legacy =
		!frm.is_new() &&
		!frm.doc.supplier_vat_pricing &&
		!["Чернетка", "Потребує доопрацювання"].includes(frm.doc.workflow_state);
	const payer = !legacy && cint(editable ? party?.custom_is_vat_payer : frm.doc.supplier_is_vat_payer);
	frm.__recurring_vat_payer = payer;
	const grid = frm.fields_dict.items.grid;
	grid.update_docfield_property("rate_excluding_vat", "is_virtual", 0);
	grid.update_docfield_property("rate_excluding_vat", "options", "parent.currency");
	grid.update_docfield_property("rate_excluding_vat", "read_only", frm.fields_dict.items.df.read_only);
	grid.update_docfield_property("rate_excluding_vat", "hidden", !payer);
	const explanation = __("Final unit price: includes 20% VAT for VAT payers; no VAT for other suppliers.");
	grid.update_docfield_property("rate", "description", legacy ? "" : explanation);
	for (const row of frm.doc.items || []) row.rate_excluding_vat = flt(flt(row.rate) / (payer ? 1.2 : 1), 6);
	if (frm.__recurring_vat_visible !== Boolean(payer)) {
		grid.reset_grid();
		frm.__recurring_vat_visible = Boolean(payer);
	}
	frm.refresh_field("items");
	if (!legacy) {
		grid.wrapper.find('[data-fieldname="rate"]').attr("title", explanation);
		const header = grid.wrapper.find('.grid-heading-row [data-fieldname="rate"] .static-area');
		if (!header.find(".rp-vat-info").length)
			header.append(` <span class="rp-vat-info">${frappe.utils.icon("info", "xs")}</span>`);
	}
	const precision = frappe.meta.get_field_precision(frm.get_docfield("grand_total"), frm.doc);
	const gross = flt(
		(frm.doc.items || []).reduce((total, row) => total + flt(row.qty) * flt(row.rate), 0),
		precision
	);
	const vat = payer ? flt(gross - gross / 1.2, precision) : 0;
	if (editable) {
		frm.doc.grand_total = gross;
		frm.doc.net_total = gross - vat;
		frm.refresh_fields(["grand_total", "net_total"]);
	}
	const totals = { payer, legacy };
	recurringPurchaseVat.set(doc, totals);
	render_recurring_vat_totals(frm, totals);
}

function render_recurring_vat_totals(frm, { payer, legacy }) {
	const money = (value) => frappe.utils.escape_html(format_currency(value, frm.doc.currency, 2));
	const wrapper = frm.fields_dict.vat_totals_html.$wrapper;
	const vat_amount = payer ? frm.doc.grand_total - frm.doc.net_total : 0;
	const note = legacy
		? __("This approved document retains its original tax template and amounts.")
		: payer
		? __("VAT calculation uses 20% for VAT payers.")
		: __("Without VAT");
	const fields = [frm.fields_dict.grand_total, frm.fields_dict.net_total];
	const card = Boolean(
		recurring_purchase_modern_view(frm) &&
			fields.every((field) => !field.df.mask && field.get_status() === "Read")
	);
	for (const field of fields) field?.$wrapper.toggleClass("rp-card-field", card);
	if (card) {
		const facts = fields.map(({ df }) => recurring_card_fact(__(df.label), money(frm.doc[df.fieldname])));
		if (!legacy) facts.push(recurring_card_fact(__("VAT"), money(vat_amount)));
		wrapper.html(`<article class="procurement-created-card rp-totals-card">
			<dl>${facts.join("")}</dl><p class="text-muted">${note}</p>
		</article>`);
		return;
	}
	const vat_total = legacy ? "" : `<div>${__("VAT")}: <strong>${money(vat_amount)}</strong></div>`;
	wrapper.html(`${vat_total}<small class="text-muted">${note}</small>`);
}
