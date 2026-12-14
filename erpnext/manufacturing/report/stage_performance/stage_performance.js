frappe.query_reports["Stage Performance"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -7),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			options: ["Employee", "Workplace", "Operation", "Workstation"],
			default: "Employee",
		},
		{ fieldname: "by_day", label: __("By Day"), fieldtype: "Check" },
		{ fieldname: "by_item", label: __("By Item"), fieldtype: "Check" },
		{ fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
		{ fieldname: "workplace", label: __("Workplace"), fieldtype: "Link", options: "Workplace" },
		{ fieldname: "operation", label: __("Operation"), fieldtype: "Link", options: "Operation" },
	],
};
