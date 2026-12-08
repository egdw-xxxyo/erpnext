// Виплати лікарняних: частина роботодавця кожного проведеного випадку, яку ще не виплачено.

const SICK_PAYMENTS = "erpnext.payroll_ua.page.sick_payments.sick_payments";

frappe.pages["sick-payments"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Sick Payments"),
		single_column: true,
	});
	const state = { rows: [] };

	const company = page.add_field({
		fieldname: "company",
		fieldtype: "Link",
		options: "Company",
		label: __("Company"),
		default: frappe.defaults.get_user_default("Company"),
		change: () => load(),
	});
	page.set_secondary_action(__("Refresh"), () => load(), "refresh");

	const $body = $(`<div class="sick-payments" style="padding: 12px 0"></div>`).appendTo(page.main);

	function load() {
		if (!company.get_value()) return;

		frappe
			.call({
				method: `${SICK_PAYMENTS}.get_data`,
				args: { company: company.get_value() },
				freeze: true,
			})
			.then(({ message }) => {
				state.rows = message.rows || [];
				render();
			});
	}

	function money(value) {
		return format_currency(flt(value), frappe.defaults.get_default("currency"));
	}

	function render() {
		if (!state.rows.length) {
			$body.html(`<p class="text-muted">${__("No unpaid sick leaves.")}</p>`);
			return;
		}

		const lines = state.rows
			.map((row, index) => {
				const person = erpnext.entity.html({
					name: row.employee_name || row.employee,
					sub: row.department,
					key: row.employee,
					route: ["Form", "Employee", row.employee],
					size: 28,
				});

				return `<tr>
					<td>${person}</td>
					<td><a href="/desk/sick-leave-case/${encodeURIComponent(row.case)}">${frappe.utils.escape_html(
					row.case
				)}</a></td>
					<td>${frappe.datetime.str_to_user(row.first_day)} – ${frappe.datetime.str_to_user(row.last_day)}</td>
					<td class="text-right">${cint(row.days)}</td>
					<td class="text-right">${money(row.gross)}</td>
					<td class="text-right"><b>${money(row.net)}</b></td>
					<td><button class="btn btn-xs btn-primary" data-index="${index}">${__("Pay")}</button></td>
				</tr>`;
			})
			.join("");

		$body.html(`
			<p class="text-muted">${__(
				"The employer part is paid during the month; the month's payroll counts it and does not pay it again."
			)}</p>
			<table class="table table-bordered">
				<thead><tr>
					<th>${__("Employee")}</th>
					<th>${__("Sick Leave Case")}</th>
					<th>${__("Period")}</th>
					<th class="text-right">${__("Employer Days")}</th>
					<th class="text-right">${__("Accrued")}</th>
					<th class="text-right">${__("To Card")}</th>
					<th></th>
				</tr></thead>
				<tbody>${lines}</tbody>
			</table>`);

		$body
			.find("button[data-index]")
			.on("click", (event) => ask_payment(state.rows[cint($(event.currentTarget).data("index"))]));
	}

	function ask_payment(row) {
		frappe.prompt(
			[
				{
					fieldtype: "HTML",
					fieldname: "details",
					options: `<p>${__("{0} accrued, {1} to the card.", [
						money(row.gross),
						money(row.net),
					])}</p>`,
				},
				{
					fieldname: "posting_date",
					fieldtype: "Date",
					label: __("Payment Date"),
					default: frappe.datetime.get_today(),
					reqd: 1,
				},
			],
			(values) =>
				frappe
					.call({
						method: `${SICK_PAYMENTS}.pay`,
						args: { case: row.case, posting_date: values.posting_date },
						freeze: true,
						freeze_message: __("Working..."),
					})
					.then(({ message }) => {
						frappe.show_alert({
							message: __("Paid through {0}", [message.case]),
							indicator: "green",
						});
						load();
					}),
			__("Pay {0}", [row.employee_name || row.employee]),
			__("Post")
		);
	}

	load();
};
