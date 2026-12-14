const ESKD_CLASSIFIER_MODULE = "erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier";
const ESKD_CLASSIFIER = "ESKD Classifier";
const ESKD_DICTIONARY = "ESKD Dictionary Entry";
const ESKD_SHOW_INACTIVE_KEY = "eskd_classifier_tree_show_inactive_v2";

frappe.treeview_settings[ESKD_CLASSIFIER] = {
	get_tree_nodes: `${ESKD_CLASSIFIER_MODULE}.get_children`,
	disable_add_node: true,
	show_expand_all: false,
	toolbar: [],
	get_label(node) {
		const esc = frappe.utils.escape_html;
		if (node.is_root) {
			return `<b>${__("ESKD")}</b> ${__("All Classes")}`;
		}
		return `<b>${esc(node.label)}</b> <span class="eskd-node-title">${esc(node.title || "")}</span>`;
	},
	onrender(node) {
		erpnext.eskd_classifier_tree.render_node(node);
	},
	onload(treeview) {
		erpnext.eskd_classifier_tree.treeview = treeview;
		treeview.page.main.addClass("eskd-classifier-tree");
		erpnext.eskd_classifier_tree.add_styles();
		treeview.args.include_inactive = erpnext.eskd_classifier_tree.show_inactive() ? 1 : 0;
		erpnext.eskd_classifier_tree.setup_search(treeview);
		erpnext.eskd_classifier_tree.setup_inactive_toggle(treeview);

		if (frappe.model.can_read(ESKD_DICTIONARY)) {
			treeview.page.add_inner_button(__("Show ESKD Dictionary"), () =>
				erpnext.eskd_classifier_tree.show_dictionary()
			);
		}
	},
	post_render(treeview) {
		if (treeview.body.find(".eskd-legend").length) return;
		$(`<div class="eskd-legend text-muted small mb-3">
			<span class="mr-4"><i class="fa fa-folder-o"></i> <b>${__("Group")}</b> — ${__(
			"2–5 digits, navigation only"
		)}</span>
			<span class="mr-4"><i class="fa fa-file-o"></i> <b>${__("Kind")}</b> — ${__(
			"6 digits, selected in the registry"
		)}</span>
			<span><i class="fa fa-eye-slash"></i> ${__("inactive — not offered in the registry")}</span>
		</div>`).prependTo(treeview.body);
	},
};

frappe.provide("erpnext.eskd_classifier_tree");

erpnext.eskd_classifier_tree.add_styles = () => {
	if (document.getElementById("eskd-classifier-tree-css")) return;
	$(`<style id="eskd-classifier-tree-css">
		.eskd-classifier-tree .tree-link { display: flex; align-items: flex-start; gap: 6px; width: 100%; }
		.eskd-classifier-tree .tree-link > span:first-child { flex: 0 0 auto; margin-top: 1px; }
		.eskd-classifier-tree .tree-link svg { vertical-align: top; }
		.eskd-classifier-tree .tree-link .tree-label { flex: 0 1 auto; min-width: 0; }
		.eskd-classifier-tree .tree-node-toolbar { display: none !important; }
		.eskd-classifier-tree .eskd-node-tail { margin-left: auto; display: flex; align-items: center; gap: 4px; }
		.eskd-classifier-tree .eskd-node-inactive > span:first-child,
		.eskd-classifier-tree .eskd-node-inactive .tree-label { opacity: 0.45; }
		.eskd-classifier-tree .eskd-node-btn { padding: 0 6px; color: var(--text-muted); }
		.eskd-classifier-tree .eskd-node-btn:hover { color: var(--text-color); }
		.eskd-classifier-tree .tree-link .eskd-node-tail .eskd-node-menu { visibility: hidden; }
		.eskd-classifier-tree .tree-link:hover .eskd-node-menu,
		.eskd-classifier-tree .tree-link.eskd-highlight .eskd-node-menu,
		.eskd-classifier-tree .eskd-node-menu.show { visibility: visible; }
		.eskd-classifier-tree .tree-link.eskd-highlight { background: var(--yellow-100); border-radius: 6px; }
		.eskd-classifier-tree .tree-link.eskd-just-created { background: var(--green-100); border-radius: 6px; animation: eskd-created 4s ease-out; }
		@keyframes eskd-created { 0%, 60% { background: var(--green-200); } 100% { background: transparent; } }
		.eskd-search-wrap { position: relative; width: 640px !important; min-width: 640px !important; flex: 0 0 640px !important; max-width: 100% !important; }
		.form-column:has(> .eskd-search-wrap), .form-group:has(> .eskd-search-wrap) { flex: 0 0 640px !important; width: 640px !important; max-width: 100% !important; }
		.eskd-search-wrap .control-input, .eskd-search-wrap .control-input-wrapper, .eskd-search-wrap input { width: 100% !important; }
		.eskd-search-wrap input { height: 38px; font-size: var(--text-base); padding-right: 32px; }
		.eskd-search-clear { position: absolute; right: 6px; top: 50%; transform: translateY(-50%); z-index: 2; }
	</style>`).appendTo(document.head);
};

erpnext.eskd_classifier_tree.show_inactive = () => localStorage.getItem(ESKD_SHOW_INACTIVE_KEY) === "1";

erpnext.eskd_classifier_tree.setup_inactive_toggle = (treeview) => {
	const label = () =>
		erpnext.eskd_classifier_tree.show_inactive()
			? `<i class="fa fa-eye"></i> ${__("Inactive shown")}`
			: `<i class="fa fa-eye-slash"></i> ${__("Inactive hidden")}`;
	const $btn = treeview.page.add_inner_button(label(), () => {
		const show = !erpnext.eskd_classifier_tree.show_inactive();
		localStorage.setItem(ESKD_SHOW_INACTIVE_KEY, show ? "1" : "0");
		treeview.args.include_inactive = show ? 1 : 0;
		$btn.html(label());
		treeview.make_tree();
	});
};

erpnext.eskd_classifier_tree.setup_search = (treeview) => {
	const field = treeview.page.add_field({
		fieldname: "eskd_search",
		fieldtype: "Link",
		options: ESKD_CLASSIFIER,
		placeholder: __("Search by code, title or title in company"),
		get_query: () => ({ query: `${ESKD_CLASSIFIER_MODULE}.classifier_query` }),
		change() {
			const code = this.get_value();
			$clear.toggle(!!code);
			if (code) erpnext.eskd_classifier_tree.reveal(treeview, code);
		},
	});
	field.$wrapper.addClass("eskd-search-wrap");
	const $clear = $(
		`<button class="btn btn-xs btn-link eskd-search-clear" title="${__(
			"Clear"
		)}"><i class="fa fa-times"></i></button>`
	)
		.hide()
		.appendTo(
			field.$wrapper.find(".control-input").length
				? field.$wrapper.find(".control-input")
				: field.$wrapper
		)
		.on("click", (e) => {
			e.preventDefault();
			field.set_value("");
			$clear.hide();
			treeview.args.reveal = "";
			treeview.body.find(".eskd-highlight").removeClass("eskd-highlight");
			treeview.body.find(".eskd-activate").remove();
		});
};

erpnext.eskd_classifier_tree.render_node = (node) => {
	const $link = node.$tree_link;
	const can_write = frappe.model.can_write(ESKD_CLASSIFIER);
	const $tail = $('<span class="eskd-node-tail"></span>').appendTo($link);

	if (!node.is_root) {
		$link.toggleClass("eskd-node-inactive", !node.data.is_active);

		if (frappe.model.can_read(ESKD_CLASSIFIER)) {
			$(
				`<button class="btn btn-xs btn-link eskd-node-btn" title="${
					can_write ? __("Edit") : __("Details")
				}"><i class="fa fa-pencil"></i></button>`
			)
				.appendTo($tail)
				.on("click", (e) => {
					e.stopPropagation();
					erpnext.eskd_classifier_tree.edit_node(node.label);
				});
		}

		if (node.expandable && !erpnext.eskd_classifier_tree.show_inactive()) {
			const shown = erpnext.eskd_classifier_tree.groups_with_inactive.has(node.data.value);
			$(
				`<button class="btn btn-xs btn-link eskd-node-btn eskd-node-eye" title="${
					shown ? __("Hide inactive") : __("Show inactive")
				}"><i class="fa ${shown ? "fa-eye" : "fa-eye-slash"}"></i></button>`
			)
				.appendTo($tail)
				.on("click", (e) => {
					e.stopPropagation();
					erpnext.eskd_classifier_tree.toggle_group_inactive(node);
				});
		}
	}

	const actions = erpnext.eskd_classifier_tree.node_actions(node);
	if (!actions.length) return;
	const $menu = $(`<span class="dropdown eskd-node-menu">
		<button class="btn btn-xs btn-link eskd-node-btn" title="${__(
			"Actions"
		)}"><i class="fa fa-ellipsis-h"></i></button>
		<div class="dropdown-menu dropdown-menu-right"></div>
	</span>`).appendTo($tail);
	actions.forEach((action) => {
		$(`<a class="dropdown-item" href="#"></a>`)
			.text(action.label)
			.appendTo($menu.find(".dropdown-menu"))
			.on("click", (e) => {
				e.preventDefault();
				e.stopPropagation();
				$menu.removeClass("show").find(".dropdown-menu").removeClass("show");
				action.click();
			});
	});
	$menu.find("button").on("click", (e) => {
		e.stopPropagation();
		const open = !$menu.hasClass("show");
		$(".eskd-node-menu.show").removeClass("show").find(".dropdown-menu").removeClass("show");
		const $dropdown = $menu.toggleClass("show", open).find(".dropdown-menu").toggleClass("show", open);
		if (open) erpnext.eskd_classifier_tree.place_menu($menu.find("button"), $dropdown);
	});
};

erpnext.eskd_classifier_tree.place_menu = ($button, $dropdown) => {
	const rect = $button[0].getBoundingClientRect();
	const width = $dropdown.outerWidth();
	const height = $dropdown.outerHeight();
	const below = window.innerHeight - rect.bottom;
	const top = below >= height + 8 || rect.top < height ? rect.bottom + 2 : rect.top - height - 2;
	$dropdown.css({
		position: "fixed",
		top: `${Math.max(4, top)}px`,
		left: `${Math.max(4, rect.right - width)}px`,
		right: "auto",
		transform: "none",
		margin: 0,
		zIndex: 1100,
	});
};

const eskd_close_menus = () =>
	$(".eskd-node-menu.show").removeClass("show").find(".dropdown-menu").removeClass("show");
$(document).on("click", eskd_close_menus);
document.addEventListener("scroll", eskd_close_menus, true);

erpnext.eskd_classifier_tree.node_actions = (node) => {
	const actions = [];
	if (node.expandable && frappe.model.can_create(ESKD_CLASSIFIER)) {
		actions.push({
			label: __("Add Child"),
			click: () => erpnext.eskd_classifier_tree.new_node({ parent: node.is_root ? "" : node.label }),
		});
	}
	if (!node.is_root && frappe.model.can_delete(ESKD_CLASSIFIER)) {
		actions.push({
			label: __("Delete"),
			click: () => frappe.model.delete_doc(ESKD_CLASSIFIER, node.label, () => node.parent.remove()),
		});
	}
	if (!node.is_root && frappe.model.can_write(ESKD_CLASSIFIER)) {
		const active = !!node.data.is_active;
		actions.push({
			label: active ? __("Make inactive") : __("Make active"),
			click: () => erpnext.eskd_classifier_tree.set_active(node, !active),
		});
	}
	if (!node.is_root && node.expandable && frappe.model.can_write(ESKD_CLASSIFIER)) {
		actions.push({
			label: __("Activate all"),
			click: () => erpnext.eskd_classifier_tree.activate_branch(node),
		});
	}
	return actions;
};

erpnext.eskd_classifier_tree.groups_with_inactive = new Set();

erpnext.eskd_classifier_tree.toggle_group_inactive = (node) => {
	const groups = erpnext.eskd_classifier_tree.groups_with_inactive;
	const key = node.data.value || "~root";
	groups.has(key) ? groups.delete(key) : groups.add(key);
	const treeview = erpnext.eskd_classifier_tree.treeview;
	treeview.args.show_inactive_in = [...groups].join(",");
	treeview.tree.load_children(node).then(() => erpnext.eskd_classifier_tree.refresh_menu(node));
};

erpnext.eskd_classifier_tree.refresh_menu = (node) => {
	node.$tree_link.find(".eskd-node-tail").remove();
	erpnext.eskd_classifier_tree.render_node(node);
};

erpnext.eskd_classifier_tree.paint_ancestors = (node) => {
	const tree = erpnext.eskd_classifier_tree.treeview.tree;
	for (let len = 2; len < node.label.length; len++) {
		const anc = tree.nodes[node.label.slice(0, len)];
		if (!anc || anc.data.is_active) continue;
		anc.data.is_active = 1;
		anc.$tree_link.removeClass("eskd-node-inactive");
		erpnext.eskd_classifier_tree.refresh_menu(anc);
	}
};

erpnext.eskd_classifier_tree.activate_branch = (node) =>
	frappe
		.xcall("erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier.activate_branch", {
			code: node.label,
		})
		.then(() => {
			node.data.is_active = 1;
			node.$tree_link.removeClass("eskd-node-inactive");
			erpnext.eskd_classifier_tree.paint_ancestors(node);
			const reload = node.loaded
				? erpnext.eskd_classifier_tree.treeview.tree.load_children(node)
				: Promise.resolve();
			return reload.then(() => {
				erpnext.eskd_classifier_tree.refresh_menu(node);
				frappe.show_alert({
					message: __("{0} and all its children activated", [node.label]),
					indicator: "green",
				});
			});
		});

erpnext.eskd_classifier_tree.set_active = (node, active) =>
	frappe.db.set_value(ESKD_CLASSIFIER, node.label, "is_active", active ? 1 : 0).then(() => {
		node.data.is_active = active ? 1 : 0;
		if (active) erpnext.eskd_classifier_tree.paint_ancestors(node);
		node.$tree_link.toggleClass("eskd-node-inactive", !active);
		erpnext.eskd_classifier_tree.refresh_menu(node);
		frappe.show_alert({
			message: active ? __("{0} activated", [node.label]) : __("{0} deactivated", [node.label]),
			indicator: active ? "green" : "orange",
		});
	});

erpnext.eskd_classifier_tree.reveal = async (treeview, code) => {
	const tree = treeview.tree;
	if (!tree || !/^\d{2,6}$/.test(code || "")) return;
	treeview.args.reveal = code;
	if (!tree.root_node.loaded) await tree.load_children(tree.root_node);

	let parent = tree.root_node;
	for (let len = 2; len <= code.length; len++) {
		let node = tree.nodes[code.slice(0, len)];
		if (!node || !parent.$ul.find(node.$tree_link).length) {
			await tree.load_children(parent);
			node = tree.nodes[code.slice(0, len)];
		}
		if (!node) return;
		if (len < code.length) {
			if (!node.loaded) {
				await tree.load_children(node);
			} else if (!node.expanded) {
				tree.expand_node(node, false);
			}
		}
		parent = node;
	}

	const target = tree.nodes[code];
	treeview.body.find(".eskd-highlight").removeClass("eskd-highlight");
	treeview.body.find(".eskd-activate").remove();
	if (!target || target.is_root) return;
	tree.set_selected_node(target);
	tree.select_link(target);
	target.$tree_link.addClass("eskd-highlight");

	if (!target.data.is_active && frappe.model.can_write(ESKD_CLASSIFIER)) {
		$(
			`<button class="btn btn-xs btn-primary eskd-activate"><i class="fa fa-eye"></i> ${__(
				"Make active"
			)}</button>`
		)
			.prependTo(target.$tree_link.find(".eskd-node-tail"))
			.on("click", (e) => {
				e.stopPropagation();
				erpnext.eskd_classifier_tree.set_active(target, true);
			});
	}
	target.$tree_link[0].scrollIntoView({ block: "center" });
};

erpnext.eskd_classifier_tree.new_node = (preset) => {
	const parent = preset.parent || "";
	const tree_node = erpnext.eskd_classifier_tree.treeview.tree.nodes[parent];
	const parent_label = parent
		? `${parent} ${(tree_node && tree_node.data && tree_node.data.title) || ""}`.trim()
		: __("All Classes");
	const expected = parent ? 1 : 2;

	const dialog = new frappe.ui.Dialog({
		title: __("New Classifier Node"),
		fields: [
			{
				fieldname: "parent_label",
				fieldtype: "Data",
				label: __("Parent Node"),
				read_only: 1,
				default: parent_label,
			},
			{
				fieldname: "parent_code",
				fieldtype: "Data",
				label: __("Parent Code"),
				read_only: 1,
				default: parent,
			},
			{
				fieldname: "full_code",
				fieldtype: "Data",
				label: __("Full Code"),
				read_only: 1,
				default: preset.code || "",
			},
			{
				fieldname: "code_part",
				fieldtype: "Data",
				label: __("Code of this Node"),
				reqd: 1,
				default: preset.code ? preset.code.slice(parent.length) : "",
				description: __("The digit that follows the parent code (two digits for a top-level class)"),
			},
			{ fieldname: "free_code", fieldtype: "Select", label: __("Free Codes") },
			{
				fieldname: "title",
				fieldtype: "Data",
				label: __("Title"),
				reqd: 1,
				default: preset.title || "",
			},
			{
				fieldname: "node_type",
				fieldtype: "Select",
				label: __("Node Type"),
				options: "Group\nItem",
				default: preset.node_type || "Group",
			},
		],
		primary_action_label: __("Create"),
		primary_action(values) {
			const code = parent + values.code_part;
			frappe
				.xcall("frappe.client.insert", {
					doc: {
						doctype: ESKD_CLASSIFIER,
						code,
						title: values.title,
						node_type: values.node_type,
						parent_eskd_classifier: parent || null,
						is_active: 1,
					},
				})
				.then(() => {
					dialog.hide();
					erpnext.eskd_classifier_tree.after_create(code, parent);
				});
		},
	});
	dialog.fields_dict.title.$input.attr({ autocomplete: "off", name: "eskd-classifier-title" });

	const sync = () => {
		const part = (dialog.get_value("code_part") || "").replace(/\D/g, "");
		if (part !== dialog.get_value("code_part")) dialog.set_value("code_part", part);
		const full = part.length === expected ? parent + part : "";
		dialog.set_value("full_code", full);
		const six = (full || parent + "0").length >= 6;
		if (six) dialog.set_value("node_type", "Item");
		dialog.set_df_property("node_type", "read_only", six ? 1 : 0);
	};
	dialog.fields_dict.code_part.$input.on("input", sync);
	dialog.fields_dict.free_code.$input.on("change", () => {
		const picked = dialog.get_value("free_code");
		if (!picked) return;
		dialog.set_value("code_part", picked.slice(parent.length)).then(sync);
	});

	dialog.show();
	sync();
	if (parent.length < 6) {
		frappe.xcall(`${ESKD_CLASSIFIER_MODULE}.get_free_codes`, { parent }).then((free) => {
			dialog.set_df_property(
				"free_code",
				"options",
				[{ label: "", value: "" }].concat(
					free.map((row) => ({
						value: row.code,
						label: row.code,
					}))
				)
			);
			dialog.set_df_property(
				"free_code",
				"description",
				free.length ? __("Next free numbers on this level") : __("No free numbers on this level")
			);
		});
	}
};

erpnext.eskd_classifier_tree.edit_node = async (code) => {
	const doc = await frappe.xcall("frappe.client.get", { doctype: ESKD_CLASSIFIER, name: code });
	const parent = doc.parent_eskd_classifier || "";
	const parent_node = parent && erpnext.eskd_classifier_tree.treeview.tree.nodes[parent];
	const parent_label = parent
		? `${parent} ${(parent_node && parent_node.data && parent_node.data.title) || ""}`.trim()
		: __("All Classes");
	const can_write = frappe.model.can_write(ESKD_CLASSIFIER);
	const six = code.length >= 6;
	const own = code.slice(parent.length);
	const below = await frappe.db.count(ESKD_CLASSIFIER, {
		filters: { name: ["like", `${code}%`] },
	});
	const children = Math.max(below - 1, 0);

	const dialog = new frappe.ui.Dialog({
		title: __("Classifier Node {0}", [code]),
		fields: [
			{
				fieldname: "parent_label",
				fieldtype: "Data",
				label: __("Parent Node"),
				read_only: 1,
				default: parent_label,
			},
			{
				fieldname: "parent_code",
				fieldtype: "Data",
				label: __("Parent Code"),
				read_only: 1,
				default: parent,
			},
			{
				fieldname: "full_code",
				fieldtype: "Data",
				label: __("Full Code"),
				read_only: 1,
				default: code,
			},
			{
				fieldname: "code_part",
				fieldtype: "Data",
				label: __("Code of this Node"),
				reqd: 1,
				read_only: can_write ? 0 : 1,
				default: own,
			},
			{ fieldname: "code_warning", fieldtype: "HTML" },
			{
				fieldname: "title",
				fieldtype: "Data",
				label: __("Title"),
				reqd: 1,
				read_only: can_write ? 0 : 1,
				default: doc.title,
			},
			{
				fieldname: "node_type",
				fieldtype: "Select",
				label: __("Node Type"),
				options: "Group\nItem",
				default: six ? "Item" : doc.node_type || "Group",
				read_only: can_write && !six ? 0 : 1,
			},
			{
				fieldname: "is_active",
				fieldtype: "Check",
				label: __("Active"),
				default: doc.is_active ? 1 : 0,
				read_only: can_write ? 0 : 1,
			},
		],
		primary_action_label: can_write ? __("Save") : null,
		primary_action(values) {
			frappe
				.xcall("frappe.client.set_value", {
					doctype: ESKD_CLASSIFIER,
					name: code,
					fieldname: {
						title: values.title,
						node_type: values.node_type,
						is_active: values.is_active,
					},
				})
				.then(() => {
					dialog.hide();
					erpnext.eskd_classifier_tree.after_create(code, parent);
				});
		},
		secondary_action_label: __("Open Full Form"),
		secondary_action() {
			dialog.hide();
			frappe.set_route("Form", ESKD_CLASSIFIER, code);
		},
	});
	dialog.fields_dict.title.$input.attr({ autocomplete: "off", name: "eskd-classifier-title" });

	const warning = (part) =>
		children
			? __(
					"Code {0} will become {1}. All {2} child nodes move to the new prefix too: their codes change from {0}… to {1}…",
					[code, parent + part, children]
			  )
			: __("Code {0} will become {1}.", [code, parent + part]);
	const sync = () => {
		const part = (dialog.get_value("code_part") || "").replace(/\D/g, "");
		if (part !== dialog.get_value("code_part")) dialog.set_value("code_part", part);
		const changed = part.length === own.length && part !== own;
		dialog.set_value("full_code", changed ? parent + part : code);
		dialog.fields_dict.code_warning.$wrapper.html(
			changed ? `<div class="alert alert-warning">${frappe.utils.escape_html(warning(part))}</div>` : ""
		);
	};
	dialog.fields_dict.code_part.$input.on("input", sync);
	dialog.show();
};

erpnext.eskd_classifier_tree.after_create = async (code, parent) => {
	const treeview = erpnext.eskd_classifier_tree.treeview;
	const tree = treeview.tree;
	const opened = Object.values(tree.nodes)
		.filter((node) => !node.is_root && node.expanded)
		.map((node) => node.label)
		.sort((a, b) => a.length - b.length || a.localeCompare(b));
	if (parent && !opened.includes(parent)) opened.push(parent);

	const target = parent ? tree.nodes[parent] : tree.root_node;
	if (target) await tree.load_children(target);
	// Reloading a level rebuilds its nodes: open again what was open, top down.
	for (const label of opened) {
		const node = tree.nodes[label];
		if (!node || !node.expandable || node.label === parent) continue;
		if (!node.expanded) await tree.load_children(node);
	}
	if (parent && tree.nodes[parent] && !tree.nodes[parent].expanded)
		tree.expand_node(tree.nodes[parent], false);

	const created = tree.nodes[code];
	if (!created) return;
	created.$tree_link.addClass("eskd-just-created");
	created.$tree_link[0].scrollIntoView({ block: "center" });
	setTimeout(() => created.$tree_link.removeClass("eskd-just-created"), 4000);
	frappe.show_alert({ message: __("{0} created", [code]), indicator: "green" });
};

erpnext.eskd_classifier_tree.show_dictionary = () => {
	const esc = frappe.utils.escape_html;
	const state = { path: [], txt: "", start: 0 };
	const dialog = new frappe.ui.Dialog({
		title: __("ESKD Dictionary"),
		size: "large",
		fields: [
			{ fieldname: "txt", fieldtype: "Data", label: __("Search by code or title") },
			{ fieldname: "crumbs", fieldtype: "HTML" },
			{ fieldname: "list", fieldtype: "HTML" },
		],
	});
	const $list = dialog.fields_dict.list.$wrapper;
	const $crumbs = dialog.fields_dict.crumbs.$wrapper;

	const open_new = (row) => {
		dialog.hide();
		erpnext.eskd_classifier_tree.new_node({
			parent: row.code.length > 2 ? row.code.slice(0, -1) : "",
			code: row.code,
			title: row.title,
			node_type: row.is_group ? "Group" : "Item",
		});
	};

	const copy_to_new = (row) =>
		frappe.xcall(`${ESKD_CLASSIFIER_MODULE}.get_copy_plan`, { code: row.code }).then((plan) => {
			if (!plan.missing.length) return open_new(row);
			const list = plan.missing
				.map((node) => `<li><b>${esc(node.code)}</b> ${esc(node.title)}</li>`)
				.join("");
			frappe.confirm(
				`${__(
					"These parent groups are not in the classifier yet and will be created first, with titles from the dictionary:"
				)}
				<ul class="mt-2 mb-2">${list}</ul>
				${__("Then the new node {0} opens for editing.", [`<b>${esc(row.code)}</b>`])}`,
				() =>
					frappe
						.xcall(`${ESKD_CLASSIFIER_MODULE}.create_missing_parents`, { code: row.code })
						.then((created) => {
							frappe.show_alert({
								message: __("Created: {0}", [created.join(", ")]),
								indicator: "green",
							});
							open_new(row);
						})
			);
		});

	const render_crumbs = () => {
		const parts = [`<a href="#" data-path="">${__("All Classes")}</a>`].concat(
			state.path.map((code) => `<a href="#" data-path="${code}">${esc(code)}</a>`)
		);
		$crumbs.html(`<div class="text-muted small mb-2">${state.txt ? "" : parts.join(" / ")}</div>`);
		$crumbs.find("a").on("click", (e) => {
			e.preventDefault();
			const target = $(e.currentTarget).data("path");
			state.path = target ? state.path.slice(0, state.path.indexOf(String(target)) + 1) : [];
			load(true);
		});
	};

	const render_rows = (data, append) => {
		if (!append) $list.empty();
		if (!append && !data.rows.length) {
			$list.html(`<div class="text-muted">${__("Nothing found")}</div>`);
			return;
		}
		data.rows.forEach((row) => {
			const can_copy = !row.added && frappe.model.can_create(ESKD_CLASSIFIER);
			const $row = $(`<div class="d-flex align-items-start py-1 border-bottom" style="gap: 8px">
				<div style="width: 70px; flex: 0 0 70px"><b>${esc(row.code)}</b></div>
				<div class="flex-grow-1">${esc(row.title)}</div>
				<div class="text-nowrap"></div>
			</div>`).appendTo($list);
			const $tail = $row.find("div:last");
			if (row.is_group && !state.txt) {
				$(
					`<button class="btn btn-xs btn-default mr-1" title="${__(
						"Open group"
					)}"><i class="fa fa-folder-open-o"></i></button>`
				)
					.appendTo($tail)
					.on("click", () => {
						state.path.push(row.code);
						load(true);
					});
			}
			if (row.added) {
				$(`<span class="text-muted small">${__("Already in classifier")}</span>`).appendTo($tail);
			} else if (can_copy) {
				$(
					`<button class="btn btn-xs btn-default" title="${__(
						"Copy to a new classifier node"
					)}"><i class="fa fa-copy"></i> ${__("Copy")}</button>`
				)
					.appendTo($tail)
					.on("click", () => copy_to_new(row));
			}
		});
		$list.find(".eskd-dict-more").remove();
		if (data.more) {
			$(
				`<div class="eskd-dict-more mt-2"><button class="btn btn-xs btn-default">${__(
					"Load more"
				)}</button></div>`
			)
				.appendTo($list)
				.find("button")
				.on("click", () => load(false));
		}
	};

	const load = (reset) => {
		if (reset) state.start = 0;
		render_crumbs();
		frappe
			.xcall(
				"erpnext.technical_documentation.doctype.eskd_dictionary_entry.eskd_dictionary_entry.get_entries",
				{
					parent: state.path[state.path.length - 1] || "",
					txt: state.txt,
					start: state.start,
				}
			)
			.then((data) => {
				state.start += data.rows.length;
				render_rows(data, !reset);
			});
	};

	let timer;
	dialog.fields_dict.txt.$input.on("input", (e) => {
		clearTimeout(timer);
		timer = setTimeout(() => {
			state.txt = $(e.target).val().trim();
			load(true);
		}, 300);
	});

	if (frappe.user.has_role(["System Manager", "Technical Documentation Manager"])) {
		dialog.set_secondary_action_label(__("Import CSV"));
		dialog.set_secondary_action(() => erpnext.eskd_classifier_tree.import_csv());
	}
	dialog.show();
	load(true);
};

erpnext.eskd_classifier_tree.import_csv = () => {
	new frappe.ui.FileUploader({
		restrictions: { allowed_file_types: [".csv"] },
		on_success(file) {
			frappe
				.xcall("erpnext.technical_documentation.eskd_classifier_import.import_dictionary", {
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
