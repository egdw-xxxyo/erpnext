const ESKD_CLASSIFIER_MODULE = "erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier";

frappe.treeview_settings["ESKD Classifier"] = {
	get_tree_nodes: `${ESKD_CLASSIFIER_MODULE}.get_children`,
	disable_add_node: true,
	show_expand_all: false,
	get_label(node) {
		const esc = frappe.utils.escape_html;
		if (node.is_root) {
			return `<b>${__("ESKD")}</b> ${__("All Classes")}`;
		}
		const title = `<span class="${node.data.is_active ? "" : "text-muted"}">${esc(
			node.title || ""
		)}</span>`;
		return `<b>${esc(node.label)}</b> ${title}`;
	},
	onrender(node) {
		if (node.is_root) return;
		const group = node.data.expandable;
		$(`<span class="indicator-pill no-indicator-dot ${group ? "gray" : "green"} ml-2"></span>`)
			.text(group ? __("Group").toLowerCase() : __("Kind").toLowerCase())
			.appendTo(node.$tree_link);
	},
	toolbar: [
		{
			label: __("Add Child"),
			condition: (node) => node.expandable && frappe.model.can_create("ESKD Classifier"),
			click(node) {
				frappe.new_doc("ESKD Classifier", { code: node.is_root ? "" : node.label });
			},
		},
	],
	extend_toolbar: true,
	onload(treeview) {
		treeview.page.add_field({
			fieldname: "eskd_search",
			fieldtype: "Link",
			options: "ESKD Classifier",
			placeholder: __("Search by code or title"),
			get_query: () => ({ query: `${ESKD_CLASSIFIER_MODULE}.classifier_query` }),
			change() {
				const code = this.get_value();
				if (code) erpnext.eskd_classifier_tree.reveal(treeview, code);
			},
		});

		if (frappe.user.has_role(["System Manager", "Technical Documentation Manager"])) {
			treeview.page.add_inner_button(__("Import CSV"), () => erpnext.eskd_classifier_tree.import_csv());
		}
	},
	post_render(treeview) {
		if (treeview.body.find(".eskd-legend").length) return;
		$(`<div class="eskd-legend text-muted small mb-3">
			<span class="mr-4"><i class="fa fa-folder-o"></i> <b>${__("Group")}</b> — ${__(
			"2–5 digits, navigation only"
		)}</span>
			<span><i class="fa fa-file-o"></i> <b>${__("Kind")}</b> — ${__("6 digits, selected in the registry")}</span>
		</div>`).prependTo(treeview.body);
	},
};

frappe.provide("erpnext.eskd_classifier_tree");

erpnext.eskd_classifier_tree.reveal = async (treeview, code) => {
	const tree = treeview.tree;
	if (!tree) return;
	if (!tree.root_node.loaded) await tree.load_children(tree.root_node);

	for (let len = 2; len < code.length; len++) {
		const node = tree.nodes[code.slice(0, len)];
		if (!node) return;
		if (!node.loaded) {
			await tree.load_children(node);
		} else if (!node.expanded) {
			tree.expand_node(node, false);
		}
	}

	const target = tree.nodes[code];
	if (!target) return;
	tree.set_selected_node(target);
	tree.select_link(target);
	target.$tree_link[0].scrollIntoView({ block: "center" });
};

erpnext.eskd_classifier_tree.import_csv = () => {
	new frappe.ui.FileUploader({
		restrictions: { allowed_file_types: [".csv"] },
		on_success(file) {
			frappe
				.xcall("erpnext.technical_documentation.eskd_classifier_import.import_classifier", {
					file_url: file.file_url,
				})
				.then(() =>
					frappe.show_alert({
						message: __("Import started, you will be notified when it finishes"),
						indicator: "blue",
					})
				);
		},
	});
};
