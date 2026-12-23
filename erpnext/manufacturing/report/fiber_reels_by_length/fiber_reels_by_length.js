frappe.query_reports["Fiber Reels by Length"] = {
	tree: true,
	name_field: "name",
	parent_field: "parent",
	initial_depth: 0,
	formatter(value, row, column, data, default_formatter) {
		if (column.fieldname === "range" && data?.indent === 1) {
			return frappe.utils.get_form_link("Batch", value, true);
		}
		if (column.fieldname === "measured_km" && data?.indent !== 0 && data?.needs_measurement) {
			return `<span class="text-warning">${__("Measurement pending")}</span>`;
		}
		if (value === null || value === undefined) {
			return "";
		}
		if (column.fieldname === "gap_km" && value) {
			const color = value < 0 ? "var(--red-600)" : "var(--green-600)";
			const shown = (value > 0 ? "+" : "") + format_number(value, null, 3);
			return `<span style="color:${color};font-weight:600">${shown}</span>`;
		}
		return default_formatter(value, row, column, data);
	},
	filters: [
		{
			fieldname: "view",
			label: __("View"),
			fieldtype: "Select",
			options: [
				{ value: "By Range", label: __("By Length") },
				{ value: "By Reel", label: __("By Reel") },
			],
			default: "By Range",
			reqd: 1,
		},
		{ fieldname: "ranges", label: __("Ranges, km"), fieldtype: "Data", default: "5, 10, 25, 50" },
		{
			fieldname: "status",
			label: __("Incoming Inspection"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "Needs Inspection", label: __("Needs Inspection", null, "Batch") },
				{ value: "Passed", label: __("Passed", null, "Batch") },
				{ value: "Failed", label: __("Failed", null, "Batch") },
				{ value: "Returned", label: __("Returned from Reject") },
			],
		},
		{
			fieldname: "item_code",
			label: __("Fiber"),
			fieldtype: "Link",
			options: "Item",
			get_query: () => ({ filters: { has_batch_no: 1 } }),
		},
		{ fieldname: "manufacturer", label: __("Manufacturer"), fieldtype: "Link", options: "Manufacturer" },
		{ fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier" },
		{
			fieldname: "attribute",
			label: __("Attribute"),
			fieldtype: "Link",
			options: "Item Attribute",
			default: "Товщина волокна",
			on_change: () => {
				frappe.query_report.set_filter_value("attribute_value", []);
			},
		},
		{
			fieldname: "attribute_value",
			label: __("Attribute Value"),
			fieldtype: "MultiSelectList",
			get_data: (txt) =>
				frappe.xcall(
					"erpnext.manufacturing.report.fiber_reels_by_length.fiber_reels_by_length.attribute_options",
					{ attribute: frappe.query_report.get_filter_value("attribute"), txt }
				),
		},
		{ fieldname: "min_km", label: __("Length from, km"), fieldtype: "Float" },
		{ fieldname: "max_km", label: __("Length to, km"), fieldtype: "Float" },
		{ fieldname: "from_date", label: __("Received from"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("Received to"), fieldtype: "Date" },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Link", options: "Warehouse" },
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" },
		{ fieldname: "show_empty", label: __("Show Empty Reels"), fieldtype: "Check" },
		{ fieldname: "needs_measurement", label: __("Needs measurement only"), fieldtype: "Check" },
	],
};
