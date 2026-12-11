const ESKD_LEVELS = { 2: "Class", 3: "Subclass", 4: "Group", 5: "Subgroup", 6: "Kind" };
const ESKD_CLASSIFIER_API = "erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier";

frappe.ui.form.on("ESKD Classifier", {
	setup(frm) {
		frm.set_query("parent_eskd_classifier", () => ({ filters: { is_group: 1 } }));
	},
	refresh(frm) {
		frm.fields_dict.title?.$input?.attr({ autocomplete: "off", name: "eskd-classifier-title" });
		if (!frm.is_new()) {
			// nodes saved before these fields existed have them empty: show, without dirtying the form
			const parent = frm.doc.parent_eskd_classifier || "";
			frm.doc.parent_code = parent;
			frm.doc.code_part = (frm.doc.code || "").slice(parent.length);
			frm.refresh_fields(["parent_code", "code_part"]);
			return;
		}
		// A node opened from the tree (parent known) or copied from the dictionary (code known)
		// keeps those values fixed; only the free digit and the title are left to fill.
		const prefilled = !!frm.doc.parent_eskd_classifier || !!frm.doc.code;
		frm.set_df_property("parent_eskd_classifier", "read_only", prefilled ? 1 : 0);
		if (frm.doc.code) {
			const parent = frm.doc.parent_eskd_classifier || "";
			if (!frm.doc.code_part) frm.set_value("code_part", frm.doc.code.slice(parent.length));
			frm.trigger("apply_code");
		} else {
			frm.trigger("load_free_codes");
		}
	},
	parent_eskd_classifier(frm) {
		const parent = frm.doc.parent_eskd_classifier || "";
		if (!frm.is_new() || (frm.doc.code && parent && frm.doc.code.startsWith(parent))) return;
		frm.set_value("code", "");
		frm.set_value("code_part", "");
		frm.trigger("load_free_codes");
	},
	free_code(frm) {
		if (!frm.is_new() || !frm.doc.free_code) return;
		const parent = frm.doc.parent_eskd_classifier || "";
		frm.set_value("code_part", frm.doc.free_code.slice(parent.length));
	},
	code_part(frm) {
		if (!frm.is_new()) return;
		const parent = frm.doc.parent_eskd_classifier || "";
		const part = (frm.doc.code_part || "").trim();
		const expected = parent ? 1 : 2;
		if (part && !/^\d+$/.test(part)) {
			frm.set_value("code_part", part.replace(/\D/g, ""));
			return;
		}
		if (parent.length >= 6) return;
		if (part.length === expected) {
			frm.set_value("code", parent + part);
			frm.trigger("apply_code");
		} else if (frm.doc.code) {
			frm.set_value("code", "");
		}
	},
	apply_code(frm) {
		const code = (frm.doc.code || "").trim();
		const valid = /^\d{2,6}$/.test(code);
		frm.set_value("level", valid ? ESKD_LEVELS[code.length] : "");
		if (valid && code.length > 2) frm.set_value("parent_eskd_classifier", code.slice(0, -1));
		frm.trigger("sync_node_type");
	},
	node_type(frm) {
		frm.set_value("is_group", frm.doc.node_type === "Group" ? 1 : 0);
	},
	sync_node_type(frm) {
		// A six-digit code is always an item; shorter ones can be either, under the same parent.
		const code = frm.doc.code || "";
		const parent = frm.doc.parent_eskd_classifier || "";
		const length = code.length || (parent ? parent.length + 1 : 2);
		if (length >= 6) frm.set_value("node_type", "Item");
		frm.set_df_property("node_type", "read_only", length >= 6 ? 1 : 0);
		frm.set_value("is_group", frm.doc.node_type === "Group" ? 1 : 0);
	},
	load_free_codes(frm) {
		const parent = frm.doc.parent_eskd_classifier || "";
		frm.set_value("level", ESKD_LEVELS[parent ? parent.length + 1 : 2] || "");
		frm.trigger("sync_node_type");
		if (parent.length >= 6) {
			frm.set_df_property("free_code", "options", []);
			return;
		}
		frappe.xcall(`${ESKD_CLASSIFIER_API}.get_free_codes`, { parent }).then((free) => {
			const options = [{ label: "", value: "" }].concat(
				free.map((row) => ({
					value: row.code,
					label: row.code,
				}))
			);
			frm.set_df_property("free_code", "options", options);
			frm.set_df_property(
				"free_code",
				"description",
				free.length ? __("Next free numbers on this level") : __("No free numbers on this level")
			);
			frm.refresh_field("free_code");
		});
	},
});
