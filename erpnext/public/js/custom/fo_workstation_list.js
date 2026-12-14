(() => {
	const settings = (frappe.listview_settings["Workstation"] ||= {});
	const onload = settings.onload;
	settings.onload = function (listview) {
		onload?.(listview);
		listview.page.add_action_item(__("Print Labels"), () => {
			const checked = listview.get_checked_items();
			if (!checked.length) {
				frappe.msgprint(__("Select at least one workstation"));
				return;
			}
			erpnext.utils.open_bulk_label_print_dialog({
				doctype: "Workstation",
				names: checked.map(({ name }) => name),
			});
		});
	};
})();
