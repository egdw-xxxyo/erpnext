(() => {
	if (erpnext.sales_order_packing) return;
	const layouts = new WeakMap();
	const packing_data = new WeakMap();
	const tab_fieldname = "__packing";
	const page_size = 12;
	const escape = frappe.utils.escape_html;
	const status_labels = {
		Draft: __("Draft"),
		Packing: __("Packing", null, "Sales Order Packing Status"),
		Packed: __("Packed", null, "Sales Order"),
		Shipped: __("Shipped", null, "Sales Order"),
		Unpacked: __("Unpacked"),
		Cancelled: __("Cancelled", null, "Sales Order"),
	};

	function normalize_tree(tree) {
		const pallets = new Map(
			(tree.pallets || []).map((pallet) => [pallet.name, { ...pallet, boxes: [] }])
		);
		const bpaks = new Map((tree.bpaks || []).map((bpak) => [bpak.name, { ...bpak, boxes: [] }]));
		const boxes = new Map();
		for (const [groups, field] of [
			[pallets, "pallet"],
			[bpaks, "bpak"],
		]) {
			for (const group of groups.values()) {
				for (const box of group.packages || []) boxes.set(box.name, { [field]: group.name, ...box });
			}
		}
		for (const box of tree.packages || []) boxes.set(box.name, { ...box });

		for (const box of boxes.values()) {
			box.qty = (box.items || []).reduce((total, item) => total + flt(item.qty), 0);
			box.serial_search = (box.items || [])
				.map((item) => item.serial_no)
				.join(" ")
				.toLowerCase();
			box.search = [box.name, box.pallet, box.bpak, box.serial_search].join(" ").toLowerCase();
			for (const [name, groups] of [
				[box.pallet, pallets],
				[box.bpak, bpaks],
			]) {
				if (!name) continue;
				if (!groups.has(name)) groups.set(name, { name, boxes: [] });
				groups.get(name).boxes.push(box);
			}
		}
		for (const [name, group] of bpaks) Object.assign(group, tree.bpak_progress?.[name]);
		return { pallets, bpaks, boxes: [...boxes.values()], has_bpak_progress: Boolean(tree.bpak_progress) };
	}

	function link(doctype, name) {
		if (!name) return "—";
		const label = escape(name);
		if (!frappe.model.can_read(doctype)) return label;
		return `<a href="${escape(frappe.utils.get_form_link(doctype, name))}">${label}</a>`;
	}

	function qty(value) {
		const number = flt(value);
		return frappe.format(
			number,
			{ fieldtype: Number.isInteger(number) ? "Int" : "Float" },
			{ inline: true }
		);
	}

	function cells(values, element = "td") {
		return values.map((value) => `<${element}>${value}</${element}>`).join("");
	}

	function table(headings, rows) {
		return `<table class="sales-order-packing-table">
			<thead><tr>${cells(headings.map(escape), "th")}</tr></thead><tbody>${rows}</tbody>
		</table>`;
	}

	function toggle(key, label, open) {
		return `<button type="button" class="sales-order-packing-toggle" data-expand="${escape(key)}"
			aria-expanded="${open}">${escape(label)}</button>`;
	}

	function status_pill(status) {
		const colors = { Shipped: "green", Packed: "blue", Packing: "orange", Cancelled: "red" };
		return status
			? `<span class="indicator-pill no-indicator-dot ${colors[status] || "gray"}">${escape(
					status_labels[status] || __(status)
			  )}</span>`
			: "—";
	}

	function item_table(items, assembly_components) {
		if (!items?.length) return `<p class="text-muted m-0">${escape(__("No items"))}</p>`;
		const grouped = new Map();
		for (const item of items) {
			const { item_code, item_name, serial_no } = item;
			if (!grouped.has(item_code)) grouped.set(item_code, { item_name, qty: 0, serials: [] });
			const row = grouped.get(item_code);
			row.qty += flt(item.qty);
			row.serials.push(
				...String(serial_no || "")
					.split(/\r?\n/)
					.map((serial) => serial.trim())
					.filter(Boolean)
			);
		}
		const rows = [...grouped]
			.map(([code, item]) => {
				const name =
					item.item_name && item.item_name !== code
						? `<strong>${escape(item.item_name)}</strong><span class="text-muted">${escape(
								code
						  )}</span>`
						: `<strong>${escape(code)}</strong>`;
				const serials = item.serials.length
					? `<ul>${item.serials.map((serial) => `<li>${escape(serial)}</li>`).join("")}</ul>`
					: "—";
				const components = assembly_components?.get(code);
				const assembly = components?.length
					? `<small class="text-muted d-block mt-1">${escape(
							__("Assembly Components")
					  )}<br>${components
							.map((part) => escape(part.item_name || part.item_code))
							.join(" · ")}</small>`
					: "";
				return `<tr>${cells([name + assembly, qty(item.qty), serials])}</tr>`;
			})
			.join("");
		const markup = table([__("Item"), __("Qty"), __("Serial Nos")], rows);
		return `<div class="sales-order-packing-items sales-order-table-frame">${markup}</div>`;
	}

	function box_table(state, boxes, { pallet = true, bpak = true } = {}) {
		const headings = [__("Box", null, "Sales Order")];
		if (pallet) headings.push(__("Pallet"));
		if (bpak) headings.push(__("BpAK"));
		headings.push(__("Qty"), __("Status"), __("Delivery Note"));
		const rows = boxes
			.map((box) => {
				const key = `box:${box.name}`;
				const open =
					state.expanded.get(key) ??
					Boolean(state.query && box.serial_search.includes(state.query));
				const values = [toggle(key, box.name, open)];
				if (pallet) values.push(link("Pallet", box.pallet));
				if (bpak) values.push(link("BpAK", box.bpak));
				values.push(qty(box.qty), status_pill(box.status), link("Delivery Note", box.delivery_note));
				const contents = open
					? `<tr><td colspan="${headings.length}">${item_table(
							box.items,
							box.bpak ? undefined : state.assembly_components
					  )}</td></tr>`
					: "";
				return `<tr>${cells(values)}</tr>${contents}`;
			})
			.join("");
		return table(headings, rows);
	}

	function bpak_progress({ planned_qty, packed_qty }) {
		if (packed_qty == null) return "—";
		const packed = qty(packed_qty);
		if (!planned_qty) return packed;
		const label = `${packed} / ${qty(planned_qty)}`;
		return `<div class="sales-order-bpak-progress">
			<span>${label}</span>
			<progress max="${planned_qty}" value="${packed_qty}" aria-label="${escape(__("Packing Progress"))}"
				aria-valuetext="${escape(label)}"></progress>
		</div>`;
	}

	function group_table(state, groups) {
		const by_bpak = state.mode === "bpak";
		const headings = by_bpak
			? [
					__("BpAK"),
					__("Status"),
					__("Packed", null, "Sales Order Packing Progress"),
					__("Boxes", null, "Sales Order"),
					__("On Pallets"),
					__("Without Pallet"),
					__("Shipped", null, "Sales Order"),
			  ]
			: [
					state.mode === "all" ? __("Packing", null, "Sales Order") : __("Pallet"),
					__("BpAK"),
					__("Boxes", null, "Sales Order"),
					__("Qty"),
					__("Shipped", null, "Sales Order"),
			  ];
		const rows = groups
			.map(({ group, matches, kind }) => {
				const { name, boxes } = group;
				const key = `${kind}:${name || ""}`;
				const open = state.expanded.get(key) ?? Boolean(state.query);
				const shipped = boxes.filter((box) => box.status === "Shipped").length;
				const shipment = boxes.length
					? `${qty(shipped)} / ${qty(boxes.length)}`
					: by_bpak
					? "—"
					: status_pill(group.status);
				const label = name || __("Boxes Without a Pallet");
				const summary = [toggle(key, label, open)];
				if (by_bpak) {
					if (group.serial_no) {
						summary[0] += `<div class="sales-order-bpak-serial"><span class="sr-only">${escape(
							__("Serial No")
						)} </span>${escape(group.serial_no)}</div>`;
					}
					const pallets = new Map();
					for (const box of boxes) {
						if (box.pallet) pallets.set(box.pallet, (pallets.get(box.pallet) || 0) + 1);
					}
					const on_pallets = [...pallets].map(
						([pallet, count]) => `${link("Pallet", pallet)} · ${qty(count)}`
					);
					summary.push(
						status_pill(group.status),
						bpak_progress(group),
						qty(boxes.length),
						on_pallets.join("<br>") || "—",
						qty(boxes.filter((box) => !box.pallet).length),
						shipment
					);
				} else {
					const bpaks = new Set(
						[kind === "bpak" ? name : group.bpak, ...boxes.map((box) => box.bpak)].filter(Boolean)
					);
					summary.push(
						[...bpaks].map((bpak) => link("BpAK", bpak)).join("<br>") || "—",
						qty(boxes.length),
						qty(boxes.reduce((total, box) => total + box.qty, 0)),
						shipment
					);
				}
				let contents = "";
				if (open) {
					const limit = state.group_limits.get(key) || page_size;
					if (matches.length) {
						contents = `<div class="sales-order-table-frame">${box_table(
							state,
							matches.slice(0, limit),
							{
								pallet: by_bpak,
								bpak: !by_bpak,
							}
						)}</div>`;
						if (matches.length > limit) {
							contents += `<button type="button" class="btn btn-default btn-sm" data-more="${escape(
								key
							)}"
							>${escape(__("Show more"))}</button>`;
						}
					} else if (group.planned?.length) {
						contents = `<strong>${escape(__("Planned Items"))}</strong>${item_table(
							group.planned
						)}`;
					} else {
						contents = `<p class="text-muted m-0">${escape(__("No boxes"))}</p>`;
					}
					contents = `<tr class="sales-order-packing-children"><td colspan="${headings.length}">${contents}</td></tr>`;
				}
				return `<tr class="sales-order-packing-group">${cells(summary)}</tr>${contents}`;
			})
			.join("");
		return table(headings, rows);
	}

	function render(state) {
		const data = state.doc ? packing_data.get(state.doc) : state.data;
		const { output, footer, previous, next, count } = state;
		state.management?.toggleClass("has-packing-overview", Boolean(data?.has_bpak_progress));
		footer.prop("hidden", true);
		if (!data?.boxes.length && !data?.pallets.size && !data?.bpaks.size) {
			output.text(
				data === undefined
					? __("Loading...")
					: data === null
					? __("Unable to load packing.")
					: __("No Package/BpAK/Pallet attachments")
			);
			return;
		}

		const by_bpak = state.mode === "bpak";
		const matches = new Set(
			data.boxes.filter(
				(box) =>
					box.search.includes(state.query) &&
					(by_bpak || !state.status || state.status === box.status)
			)
		);
		let rows = [];
		if (state.mode === "box") {
			rows = [...matches];
		} else {
			const groups = [...(by_bpak ? data.bpaks : data.pallets).values()].map((group) => ({
				group,
				kind: by_bpak ? "bpak" : "pallet",
			}));
			if (state.mode === "all") {
				const loose = data.boxes.filter((box) => !box.pallet);
				if (loose.length) groups.push({ group: { boxes: loose }, kind: "loose" });
				for (const group of data.bpaks.values()) {
					if (!group.boxes.length) groups.push({ group, kind: "bpak" });
				}
			}
			for (const row of groups) {
				const { boxes, name, serial_no, status } = row.group;
				const status_matches = !state.status || state.status === status;
				if (by_bpak && !status_matches) continue;
				const group_matches =
					(by_bpak || !boxes.length) &&
					status_matches &&
					[name, serial_no].join(" ").toLowerCase().includes(state.query);
				row.matches = group_matches ? boxes : boxes.filter((box) => matches.has(box));
				if (row.matches.length || group_matches) rows.push(row);
			}
		}
		if (!rows.length) {
			output.text(__("No results found"));
			return;
		}
		state.page = Math.min(state.page, Math.ceil(rows.length / page_size) - 1);
		const start = state.page * page_size;
		const end = Math.min(start + page_size, rows.length);
		const shown = rows.slice(start, end);
		output.html(state.mode === "box" ? box_table(state, shown) : group_table(state, shown));
		if (rows.length > page_size) {
			count.text(__("{0}–{1} of {2}", [start + 1, end, rows.length]));
			previous.prop("disabled", start === 0);
			next.prop("disabled", end === rows.length);
			footer.prop("hidden", false);
		}
	}

	function make_viewer(parent) {
		const panel = $('<section class="frappe-control sales-order-packing">').appendTo(parent);
		const toolbar = $('<div class="sales-order-packing-toolbar">').appendTo(panel);
		const search_label = __("Search pallet, BpAK, box or serial number");
		const search_field = $('<div class="sales-order-packing-search">').appendTo(toolbar);
		$(frappe.utils.icon("search", "sm")).attr("aria-hidden", "true").appendTo(search_field);
		const search = $('<input type="search">')
			.attr({ placeholder: search_label, "aria-label": search_label })
			.appendTo(search_field);
		const modes = $('<div class="sales-order-packing-modes" role="group">')
			.attr("aria-label", __("Packing View"))
			.appendTo(toolbar);
		for (const [name, label] of [
			["all", __("All", null, "Sales Order Packing")],
			["bpak", __("BpAK")],
			["pallet", __("Pallets")],
			["box", __("Boxes", null, "Sales Order")],
		]) {
			$('<button type="button" class="btn btn-default btn-sm">')
				.attr("data-mode", name)
				.text(label)
				.appendTo(modes);
		}
		const status_field = $('<div class="sales-order-packing-status">').appendTo(toolbar);
		const status = $("<select>").attr("aria-label", __("Status")).appendTo(status_field);
		$(frappe.utils.icon("chevron-down", "sm")).attr("aria-hidden", "true").appendTo(status_field);
		$("<option>").val("").text(__("All Statuses")).appendTo(status);
		for (const [name, label] of Object.entries(status_labels)) {
			$("<option>").val(name).text(label).appendTo(status);
		}

		const output = $('<div class="sales-order-packing-output sales-order-table-frame">').appendTo(panel);
		const footer = $('<div class="sales-order-packing-pages" hidden>').appendTo(panel);
		const count = $('<span aria-live="polite">').appendTo(footer);
		const previous = $('<button type="button" class="btn btn-default btn-sm">')
			.text(__("Previous"))
			.appendTo(footer);
		const next = $('<button type="button" class="btn btn-default btn-sm">')
			.text(__("Next"))
			.appendTo(footer);
		const state = {
			panel,
			search,
			status_input: status,
			modes,
			output,
			footer,
			count,
			previous,
			next,
			query: "",
			status: "",
			page: 0,
			expanded: new Map(),
			group_limits: new Map(),
			assembly_components: new Map(),
		};
		set_mode(state, "all");
		function filter() {
			state.page = 0;
			state.expanded.clear();
			state.group_limits.clear();
			render(state);
		}
		modes.on("click", "[data-mode]", (event) => {
			set_mode(state, event.currentTarget.dataset.mode);
			state.page = 0;
			render(state);
		});
		search.on("input", () => {
			state.query = search.val().trim().toLowerCase();
			filter();
		});
		status.on("change", () => {
			state.status = status.val();
			filter();
		});
		previous.add(next).on("click", (event) => {
			state.page += event.currentTarget === next[0] ? 1 : -1;
			render(state);
			if (event.currentTarget.disabled) (next.prop("disabled") ? previous : next)[0].focus();
		});
		output.on("click", "[data-expand], [data-more]", (event) => {
			const button = event.currentTarget;
			const { expand, more } = button.dataset;
			const key = expand || more;
			if (expand) state.expanded.set(key, button.getAttribute("aria-expanded") !== "true");
			else state.group_limits.set(key, (state.group_limits.get(key) || page_size) + page_size);
			render(state);
			const controls = output.find(more ? "[data-more], [data-expand]" : "[data-expand]").get();
			(
				controls.find((control) => control.dataset.more === key) ||
				controls.find((control) => control.dataset.expand === key)
			)?.focus({ preventScroll: true });
		});
		return state;
	}

	function make_layout(frm, items) {
		const layout = frm.layout;
		const { current_tab, section, column } = layout;
		const tab = layout.make_tab({ fieldname: tab_fieldname, label: "Packing" });
		const parent = layout.section.body;
		Object.assign(layout, { current_tab, section, column });
		tab.tab_link.insertAfter(items.tab.tab_link);
		tab.wrapper.insertAfter(items.tab.wrapper);

		const state = make_viewer(parent);
		const management = $('<details class="sales-order-packing-management">').appendTo(tab.wrapper);
		$("<summary>").text(__("Manage Attachments")).appendTo(management);
		const shortcut = $(
			'<button type="button" class="btn btn-default btn-sm sales-order-packing-shortcut">'
		)
			.text(__("View Packing"))
			.insertAfter(items.$wrapper)
			.on("click", () => open(frm));
		return Object.assign(state, { tab, management, shortcut, moved: [] });
	}

	function open(frm) {
		const state = layouts.get(frm);
		if (!state || state.doc !== frm.doc || state.tab.is_hidden()) return;
		state.tab.set_active();
		requestAnimationFrame(() => {
			if (state.doc !== frm.doc || !state.tab.is_active() || !state.panel[0].isConnected) return;
			frm.page.wrapper[0]?.scrollIntoView({ block: "start", behavior: "instant" });
			state.tab.tab_link.find("button")[0]?.focus({ preventScroll: true });
		});
	}

	function set_mode(state, mode) {
		state.mode = mode;
		state.modes
			.find("button")
			.each((_, button) => button.setAttribute("aria-pressed", button.dataset.mode === mode));
	}

	function move_management(frm, state) {
		if (state.moved.length) return;
		for (const name of ["attachments_section", "bpaks_section"]) {
			const section = frm.layout.sections_dict[name];
			if (!section) continue;
			const marker = document.createComment("sales-order-attachment-section");
			section.wrapper.before(marker).appendTo(state.management);
			const original_tabs = section.fields_list.map((field) => [field, field.tab]);
			for (const [field] of original_tabs) field.tab = state.tab;
			state.moved.push({ marker, section, original_tabs });
		}
		state.management.prop("hidden", !state.moved.length);
	}

	function apply(frm, enabled) {
		const items = frm.get_field("items");
		const tree_field = frm.get_field("attachment_tree_html");
		const show =
			enabled && !frm.is_new() && items?.tab && tree_field && tree_field.get_status() !== "None";
		let state = layouts.get(frm);
		if (state?.tab.layout !== frm.layout) state = undefined;
		if (!show) {
			if (!state) return;
			if (state.tab.is_active()) items?.tab?.set_active();
			state.tab.df.hidden = 1;
			state.tab.refresh();
			state.shortcut.prop("hidden", true);
			for (const { marker, section, original_tabs } of state.moved) {
				marker.replaceWith(section.wrapper[0]);
				for (const [field, tab] of original_tabs) field.tab = tab;
			}
			state.moved = [];
			return;
		}
		if (!state) {
			state = make_layout(frm, items);
			layouts.set(frm, state);
		}
		if (state.doc !== frm.doc) {
			Object.assign(state, {
				doc: frm.doc,
				query: "",
				status: "",
				page: 0,
				expanded: new Map(),
				group_limits: new Map(),
			});
			state.search.val("");
			state.status_input.val("");
			state.management.prop("open", false);
			set_mode(state, "all");
		}
		const read_components = erpnext.sales_item_variants?.read_component_snapshot;
		state.assembly_components = new Map();
		for (const variant of frm.doc.selected_variants || []) {
			if (read_components && variant.component_snapshot) {
				state.assembly_components.set(variant.item_code, read_components(variant.component_snapshot));
			}
		}
		move_management(frm, state);
		state.tab.df.hidden = 0;
		state.tab.refresh();
		state.shortcut.prop("hidden", items.get_status() === "None");
		if (window.location.hash === `#${tab_fieldname}`) state.tab.set_active();
		render(state);
	}

	function update(frm, tree) {
		packing_data.set(frm.doc, tree ? normalize_tree(tree) : null);
		const state = layouts.get(frm);
		if (state?.doc === frm.doc && !state.tab.df.hidden) render(state);
	}

	function mount(parent, tree, components) {
		const state = make_viewer(parent);
		state.data = normalize_tree(tree || {});
		state.assembly_components = new Map(Object.entries(components || {}));
		render(state);
	}

	erpnext.sales_order_packing = { apply, update, mount, open };
})();
