frappe.query_reports["Unit Genealogy"] = {
	filters: [
		{
			fieldname: "code",
			label: __("Unit, Serial No or Batch"),
			fieldtype: "Data",
			reqd: 1,
		},
		{
			fieldname: "direction",
			label: __("Direction"),
			fieldtype: "Select",
			options: [
				{ value: "Components", label: __("Components") },
				{ value: "Where Used", label: __("Where Used") },
			],
			default: "Components",
		},
	],
	tree: true,
	name_field: "id",
	parent_field: "parent_id",
	initial_depth: 5,
};
