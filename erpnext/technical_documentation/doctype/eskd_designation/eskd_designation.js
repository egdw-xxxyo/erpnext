const ESKD_DESIGNATION_MODULE = "erpnext.technical_documentation.doctype.eskd_designation.eskd_designation";
const ESKD_PART_CLASSES = ["71", "72", "73", "74", "75", "76"];

frappe.ui.form.on("ESKD Designation", {
	setup(frm) {
		frm.set_query("prefix", () => ({ filters: { status: "Active" } }));
		frm.set_query("classifier", () => ({
			query: "erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier.classifier_query",
			filters: { is_group: 0, is_active: 1 },
		}));
	},
	onload(frm) {
		if (frm.is_new() && !frm.doc.prefix) {
			const company = frappe.defaults.get_user_default("Company");
			if (company) {
				frappe.db
					.get_value("ESKD Prefix", { company, is_default: 1, status: "Active" }, "name")
					.then((r) => r.message?.name && frm.set_value("prefix", r.message.name));
			}
		}
	},
	refresh(frm) {
		erpnext.eskd_designation.render_hint(frm);
		erpnext.eskd_designation.render_items(frm);
		if (!frm.is_new() && frm.perm[0]?.write) {
			frm.add_custom_button(__("Add Drawing"), () => erpnext.eskd_designation.add_drawing(frm));
			frm.add_custom_button(__("Change Number"), () => erpnext.eskd_designation.change_number(frm));
		}
		if (
			!frm.is_new() &&
			frm.doc.status === "Valid" &&
			frappe.user.has_role(["System Manager", "Technical Documentation Manager"])
		) {
			frm.add_custom_button(__("Annul"), () =>
				frappe.confirm(__("Annul designation {0}? The number stays taken.", [frm.doc.name]), () =>
					frappe
						.xcall(`${ESKD_DESIGNATION_MODULE}.annul`, { name: frm.doc.name })
						.then(() => frm.reload_doc())
				)
			);
		}
	},
	prefix: (frm) => erpnext.eskd_designation.recompute(frm),
	reg_no: (frm) => erpnext.eskd_designation.recompute(frm),
	classifier(frm) {
		if (frm.doc.classifier) {
			const is_part = ESKD_PART_CLASSES.includes(frm.doc.classifier.slice(0, 2));
			frm.set_value("item_type", is_part ? "Part" : "Assembly Unit");
		}
		erpnext.eskd_designation.recompute(frm);
	},
});

frappe.provide("erpnext.eskd_designation");

erpnext.eskd_designation.recompute = (frm) => {
	const { prefix, classifier, reg_no } = frm.doc;
	const designation =
		prefix && classifier && reg_no ? `${prefix}.${classifier}.${String(reg_no).padStart(3, "0")}` : "";
	frm.set_value("designation", designation);
	erpnext.eskd_designation.render_hint(frm);
};

erpnext.eskd_designation.render_hint = (frm) => {
	const field = frm.get_field("reg_no");
	field.$wrapper.find(".eskd-reg-hint").remove();
	const { prefix, classifier } = frm.doc;
	if (!frm.is_new() || !prefix || !classifier) return;

	frappe.xcall(`${ESKD_DESIGNATION_MODULE}.get_reg_no_hint`, { prefix, classifier }).then((hint) => {
		field.$wrapper.find(".eskd-reg-hint").remove();
		const esc = frappe.utils.escape_html;
		const existing_rows = hint.existing
			.map((d) => `<div>${String(d.reg_no).padStart(3, "0")} · ${esc(d.title)} · ${__(d.status)}</div>`)
			.join("");
		const same_title = hint.existing.find(
			(d) => frm.doc.title && d.title.trim().toLowerCase() === frm.doc.title.trim().toLowerCase()
		);
		const $hint = $(`<div class="eskd-reg-hint small text-muted mt-1">
			${__("next free: {0}", [String(hint.next_free).padStart(3, "0")])}
			${hint.used ? ` · ${__("taken: {0}", [esc(hint.used)])}` : ""}
			<button class="btn btn-xs btn-default ml-2">${__("Fill in next free")}</button>
			${
				existing_rows
					? `<div class="mt-2"><b>${__("Already exists with code {0}", [
							esc(`${prefix}.${classifier}`),
					  ])}</b>${existing_rows}</div>`
					: ""
			}
			${
				same_title
					? `<div class="text-warning mt-1">${__(
							"A similar title already exists — maybe it is the same part"
					  )}: ${esc(same_title.name)}</div>`
					: ""
			}
		</div>`).appendTo(field.$wrapper);
		$hint.find("button").on("click", () => frm.set_value("reg_no", hint.next_free));
	});
};

erpnext.eskd_designation.PART_KIND = "Part or Assembly Unit";

erpnext.eskd_designation.render_item_actions = (frm, wrapper) => {
	if (frm.doc.status === "Annulled") return;
	const $bar = $(`<div class="mb-3" style="display:flex;gap:8px;"></div>`).appendTo(wrapper);
	$(`<button class="btn btn-xs btn-default">${__("Link Existing Item")}</button>`)
		.appendTo($bar)
		.on("click", () => erpnext.eskd_designation.link_item_dialog(frm));
	if (frappe.model.can_create("Item")) {
		$(`<button class="btn btn-xs btn-default">${__("New Item")}</button>`)
			.appendTo($bar)
			.on("click", () =>
				frappe.new_doc("Item", {
					eskd_kind: erpnext.eskd_designation.PART_KIND,
					eskd_designation: frm.doc.name,
				})
			);
	}
};

erpnext.eskd_designation.link_item_dialog = (frm) => {
	const dialog = new frappe.ui.Dialog({
		title: __("Link Existing Item"),
		fields: [
			{
				fieldname: "item",
				fieldtype: "Link",
				options: "Item",
				label: __("Item"),
				reqd: 1,
				get_query: () => ({ filters: { disabled: 0 } }),
			},
		],
		primary_action_label: __("Attach Item"),
		async primary_action({ item }) {
			const current = await frappe.db.get_value("Item", item, "eskd_designation");
			const other = current.message && current.message.eskd_designation;
			const link = () =>
				frappe.db
					.set_value("Item", item, {
						eskd_kind: erpnext.eskd_designation.PART_KIND,
						eskd_designation: frm.doc.name,
					})
					.then(() => {
						dialog.hide();
						erpnext.eskd_designation.render_items(frm);
						frappe.show_alert({ message: __("Item {0} linked", [item]), indicator: "green" });
					});
			if (other && other !== frm.doc.name) {
				frappe.confirm(__("Item {0} already uses {1}. Replace it?", [item, other]), link);
			} else {
				link();
			}
		},
	});
	dialog.show();
};

erpnext.eskd_designation.render_items = (frm) => {
	const wrapper = frm.get_field("items_html").$wrapper.empty();
	if (frm.is_new()) return;
	erpnext.eskd_designation.render_item_actions(frm, wrapper);
	frappe.db
		.get_list("Item", {
			filters: { eskd_designation: frm.doc.name },
			fields: ["name", "item_name", "item_group", "disabled"],
			limit: 0,
		})
		.then((rows) => {
			if (!rows.length) {
				$(`<div class="text-muted mb-2">${__("Not selected in any item yet")}</div>`).appendTo(
					wrapper
				);
				return;
			}
			const esc = frappe.utils.escape_html;
			new erpnext.DataTable({
				parent: wrapper,
				storage_key: "eskd-designation-items",
				max_height: "320px",
				rows,
				columns: [
					{
						key: "name",
						label: __("Item Code"),
						html: (row) =>
							`<a href="/app/item/${encodeURIComponent(row.name)}">${esc(row.name)}</a>`,
					},
					{ key: "item_name", label: __("Item Name"), html: (row) => esc(row.item_name) },
					{ key: "item_group", label: __("Item Group"), html: (row) => esc(row.item_group) },
					{
						key: "disabled",
						label: __("Active"),
						html: (row) => (row.disabled ? __("No") : __("Yes")),
					},
				],
			});
		});
};

const ESKD_PART_DOC_KINDS = ["Part Drawing", "Part Electronic Model", "Other"];
const ESKD_ASSEMBLY_DOC_KINDS = [
	"Assembly Drawing",
	"Assembly Electronic Model",
	"General Arrangement Drawing",
	"Overall Dimension Drawing",
	"Installation Drawing",
	"Wiring Installation Drawing",
	"Theoretical Drawing",
	"Packaging Drawing",
	"Scheme",
	"Other",
];
const ESKD_MODEL_EXTENSIONS = ["step", "stp"];

erpnext.eskd_designation.file_extension = (url) => {
	const name = (url || "").split("/").pop();
	return name.includes(".") ? name.split(".").pop().toLowerCase() : "";
};

erpnext.eskd_designation.suggest_kind = (frm, ext) => {
	const is_part = frm.doc.item_type === "Part";
	if (ESKD_MODEL_EXTENSIONS.includes(ext)) {
		return is_part ? "Part Electronic Model" : "Assembly Electronic Model";
	}
	return is_part ? "Part Drawing" : "Assembly Drawing";
};

erpnext.eskd_designation.next_revision = (frm, kind, scheme_code, ext) => {
	const same = (frm.doc.drawings || []).filter(
		(row) =>
			row.doc_kind === kind &&
			(row.scheme_code || "") === (scheme_code || "") &&
			erpnext.eskd_designation.file_extension(row.file) === ext
	);
	return same.reduce((max, row) => Math.max(max, row.revision || 0), 0) + 1;
};

erpnext.eskd_designation.add_drawing = (frm) => {
	const kinds = frm.doc.item_type === "Part" ? ESKD_PART_DOC_KINDS : ESKD_ASSEMBLY_DOC_KINDS;
	const refresh_defaults = () => {
		const values = dialog.get_values(true);
		const ext = erpnext.eskd_designation.file_extension(values.file);
		const is_model = ESKD_MODEL_EXTENSIONS.includes(ext);
		dialog.set_value(
			"revision",
			erpnext.eskd_designation.next_revision(frm, values.doc_kind, values.scheme_code, ext)
		);
		if (is_model) dialog.set_value("format", "");
	};
	const dialog = new frappe.ui.Dialog({
		title: __("Add Drawing"),
		fields: [
			{
				fieldname: "file",
				fieldtype: "Attach",
				label: __("File"),
				reqd: 1,
				options: { restrictions: { allowed_file_types: [".pdf", ".dwg", ".dxf", ".step", ".stp"] } },
				onchange() {
					const ext = erpnext.eskd_designation.file_extension(this.get_value());
					if (ext) dialog.set_value("doc_kind", erpnext.eskd_designation.suggest_kind(frm, ext));
					refresh_defaults();
				},
			},
			{
				fieldname: "doc_kind",
				fieldtype: "Select",
				label: __("Document Kind"),
				reqd: 1,
				options: kinds.map((value) => ({ value, label: __(value) })),
				default: erpnext.eskd_designation.suggest_kind(frm, ""),
				onchange: refresh_defaults,
			},
			{
				fieldname: "scheme_code",
				fieldtype: "Select",
				label: __("Scheme Code"),
				options: frappe.meta.get_docfield("ESKD Drawing", "scheme_code").options,
				depends_on: 'eval:doc.doc_kind == "Scheme"',
				mandatory_depends_on: 'eval:doc.doc_kind == "Scheme"',
				onchange: refresh_defaults,
			},
			{
				fieldname: "doc_seq",
				fieldtype: "Int",
				label: __("Scheme Sequence"),
				depends_on: 'eval:doc.doc_kind == "Scheme"',
			},
			{ fieldtype: "Column Break" },
			{
				fieldname: "format",
				fieldtype: "Select",
				label: __("Format"),
				options: "\nA4\nA3\nA2\nA1",
				default: frm.doc.drawing_format,
			},
			{ fieldname: "sheets", fieldtype: "Int", label: __("Sheets"), default: 1 },
			{ fieldname: "revision", fieldtype: "Int", label: __("Revision"), reqd: 1, default: 1 },
		],
		primary_action_label: __("Add"),
		primary_action(values) {
			frm.add_child("drawings", values);
			frm.save().then(() => dialog.hide());
		},
	});
	dialog.show();
	refresh_defaults();
};

erpnext.eskd_designation.change_number = (frm) => {
	const dialog = new frappe.ui.Dialog({
		title: __("Change Number"),
		fields: [
			{
				fieldname: "prefix",
				fieldtype: "Link",
				label: __("Prefix"),
				options: "ESKD Prefix",
				reqd: 1,
				default: frm.doc.prefix,
				get_query: () => ({ filters: { status: "Active" } }),
			},
			{
				fieldname: "classifier",
				fieldtype: "Link",
				label: __("Classifier Code"),
				options: "ESKD Classifier",
				reqd: 1,
				default: frm.doc.classifier,
				get_query: () => ({
					query: "erpnext.technical_documentation.doctype.eskd_classifier.eskd_classifier.classifier_query",
					filters: { is_group: 0, is_active: 1 },
				}),
			},
			{
				fieldname: "reg_no",
				fieldtype: "Int",
				label: __("Registration Number"),
				reqd: 1,
				default: frm.doc.reg_no,
			},
		],
		primary_action_label: __("Change"),
		primary_action(values) {
			frappe
				.xcall(`${ESKD_DESIGNATION_MODULE}.change_number`, { name: frm.doc.name, ...values })
				.then((name) => {
					dialog.hide();
					frappe.set_route("Form", "ESKD Designation", name);
				});
		},
	});
	dialog.show();
};
