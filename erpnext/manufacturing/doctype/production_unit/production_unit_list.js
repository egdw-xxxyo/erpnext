const PRODUCTION_UNIT_COLORS = {
	Free: "gray",
	"In Work": "blue",
	"Under Repair": "orange",
	Scrapped: "darkgrey",
	Ready: "cyan",
	Merged: "lightblue",
	Manufactured: "purple",
	Completed: "green",
};

const print_unit_roll = (listview) =>
	frappe.call("erpnext.manufacturing.flow.labels.roll_defaults").then(({ message }) =>
		frappe.prompt(
			[
				{ fieldname: "count", fieldtype: "Int", label: __("Labels"), default: 300, reqd: 1 },
				{
					fieldname: "base_item",
					fieldtype: "Link",
					options: "Item",
					label: __("Base Item"),
					description: __("The labels are marked at once. Leave empty to mark them by scanning"),
					get_query: () => ({ query: "erpnext.manufacturing.flow.marking.markable_query" }),
				},
				{
					fieldname: "label_template",
					fieldtype: "Link",
					label: __("Label Template"),
					options: "Label Template",
					default: message.label_template,
					get_query: () => ({ filters: { reference_doctype: "Production Unit" } }),
					reqd: 1,
				},
				{
					fieldname: "printer",
					fieldtype: "Link",
					label: __("Label Printer"),
					options: "Label Printer",
					default: message.printer,
					reqd: 1,
				},
			],
			(values) =>
				frappe
					.call("erpnext.manufacturing.flow.labels.make_unit_roll", values)
					.then(({ message: roll }) => {
						frappe.show_alert({
							message: __("Printed {0} labels: {1} – {2}", [roll.count, roll.first, roll.last]),
							indicator: "green",
						});
						listview.refresh();
					}),
			__("Print Unit Labels"),
			__("Print")
		)
	);

const mark_units = (listview) => {
	const names = listview.get_checked_items(true);
	if (!names.length) {
		frappe.msgprint(__("Select at least one unit"));
		return;
	}
	frappe.prompt(
		{
			fieldname: "item_code",
			fieldtype: "Link",
			options: "Item",
			label: __("Base Item"),
			reqd: 1,
			get_query: () => ({ query: "erpnext.manufacturing.flow.marking.markable_query" }),
		},
		({ item_code }) =>
			frappe
				.call({
					method: "erpnext.manufacturing.flow.marking.mark_units",
					args: { names, item_code },
					freeze: true,
				})
				.then(({ message }) => {
					frappe.show_alert({ message: __("Units marked: {0}", [message]), indicator: "green" });
					listview.refresh();
				}),
		__("Mark Units"),
		__("Mark Units")
	);
};

frappe.listview_settings["Production Unit"] = {
	get_indicator(doc) {
		return [
			__(doc.status, null, "Production Unit"),
			PRODUCTION_UNIT_COLORS[doc.status] || "gray",
			`status,=,${doc.status}`,
		];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Print Unit Labels"), () => {
			print_unit_roll(listview);
		});
		listview.page.add_action_item(__("Mark Units"), () => mark_units(listview));
		listview.page.add_inner_button(__("Under Repair"), () =>
			listview.filter_area
				.clear()
				.then(() => listview.filter_area.add([["Production Unit", "status", "=", "Under Repair"]]))
		);
	},
};
