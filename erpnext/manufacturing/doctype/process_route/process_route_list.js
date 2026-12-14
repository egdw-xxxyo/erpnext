frappe.listview_settings["Process Route"] = {
	get_indicator(doc) {
		const colors = { Draft: "orange", Active: "green", Archived: "gray" };
		return [__(doc.status, null, "Process Route"), colors[doc.status], `status,=,${doc.status}`];
	},
};
