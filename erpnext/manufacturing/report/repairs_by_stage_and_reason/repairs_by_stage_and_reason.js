frappe.query_reports["Repairs by Stage and Reason"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{ fieldname: "route", label: __("Process Route"), fieldtype: "Link", options: "Process Route" },
		{ fieldname: "operation", label: __("Operation"), fieldtype: "Link", options: "Operation" },
		{
			fieldname: "repair_reason",
			label: __("Repair Reason"),
			fieldtype: "Link",
			options: "Repair Reason",
		},
		{
			fieldname: "view",
			label: __("Report View"),
			fieldtype: "Select",
			options: [
				{ value: "Summary", label: __("By Stage and Reason") },
				{ value: "Detail", label: __("Every Repair") },
			],
			default: "Summary",
		},
	],
};
