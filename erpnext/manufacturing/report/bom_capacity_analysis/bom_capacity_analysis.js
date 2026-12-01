const MIN_TABLE_HEIGHT = 240;
const FOOTER_SPACE = 96;

const fit_table = (datatable) => {
	const scrollable = datatable?.wrapper?.querySelector(".dt-scrollable");
	const main = scrollable?.closest(".main-section");
	if (!main) return;
	const top = scrollable.getBoundingClientRect().top - main.getBoundingClientRect().top + main.scrollTop;
	const content = scrollable.scrollHeight;
	scrollable.style.height = `${Math.max(
		Math.min(content, main.clientHeight - top - FOOTER_SPACE),
		Math.min(content, MIN_TABLE_HEIGHT)
	)}px`;
};

const fit_table_later = (datatable) => requestAnimationFrame(() => fit_table(datatable));

frappe.query_reports["BOM Capacity Analysis"] = {
	tree: true,
	initial_depth: 99,
	filters: [
		{
			fieldname: "bom",
			label: __("BOM"),
			fieldtype: "Link",
			options: "BOM",
			reqd: 1,
			get_query: () => ({ filters: { docstatus: 1, is_active: 1 } }),
		},
		{
			fieldname: "qty_to_make",
			label: __("How Many Do We Want to Make"),
			fieldtype: "Int",
		},
		{
			fieldname: "warehouse",
			label: __("Warehouse"),
			fieldtype: "Link",
			options: "Warehouse",
			get_query: () => ({
				filters: {
					is_group: 0,
					disabled: 0,
					...(frappe.query_report.get_filter_value("include_rejected")
						? {}
						: { is_rejected_warehouse: 0 }),
				},
			}),
		},
		{
			fieldname: "show_free_stock",
			label: __("Show Free Stock"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "include_subassemblies",
			label: __("Include Sub-assemblies"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "include_rejected",
			label: __("Include Rejected Warehouses"),
			fieldtype: "Check",
		},
		{
			fieldname: "to_order_only",
			label: __("Only Items to Order"),
			fieldtype: "Check",
			depends_on: "eval: doc.qty_to_make",
		},
		{
			fieldname: "check_item",
			label: __("Check Stock of Item"),
			fieldtype: "Link",
			options: "Item",
		},
		{
			fieldname: "check_qty",
			label: __("How Many Do We Need"),
			fieldtype: "Float",
			depends_on: "eval: doc.check_item",
			description: __("Leave empty to take it from the BOM"),
		},
	],
	onload(report) {
		report.$report_message.removeClass("text-muted small");
		$(window)
			.off("resize.bom_capacity")
			.on(
				"resize.bom_capacity",
				frappe.utils.debounce(() => fit_table_later(report.datatable), 150)
			);
	},
	after_datatable_render: fit_table_later,
	formatter(value, row, column, data, default_formatter) {
		const formatted = default_formatter(value, row, column, data);
		if (
			(column.fieldname.endsWith("_shortage") || column.fieldname.endsWith("_order_more")) &&
			data &&
			data[column.fieldname] > 0
		) {
			return `<b>${formatted}</b>`;
		}
		if (column.fieldname === "item_name" && data && data.is_subassembly) {
			return `${formatted} <span class="text-muted small">· ${__("Sub-assembly")}</span>`;
		}
		return formatted;
	},
};
