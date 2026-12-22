(() => {
	const api = "erpnext.selling.doctype.sales_order.variant_selection";
	const request_api = "erpnext.selling.doctype.production_request.production_request";
	const template_filters = {
		has_variants: 1,
		variant_based_on: "Item Attribute",
		disabled: 0,
		available_for_sales_selection: 1,
	};

	function value_control(
		parent,
		attribute,
		value,
		on_change,
		{ editable = true, empty_label = __("Any Value") } = {}
	) {
		const label = __(attribute.label);
		if (!editable) {
			return $("<span>")
				.text(value ? display_value(attribute, value) : "—")
				.appendTo(parent);
		}
		if (attribute.kind === "check") {
			const group = $('<div class="sales-item-variant-check">').appendTo(parent);
			const toggle = $("<label>").appendTo(group);
			const field = $('<input type="checkbox">').attr("aria-label", label).appendTo(toggle);
			const status = $("<span>").appendTo(toggle);
			const clear = $('<button type="button" class="btn btn-default sales-item-variant-clear">')
				.attr({ "aria-label": __("Clear {0}", [label]), title: __("Clear") })
				.append(frappe.utils.icon("x", "xs"))
				.appendTo(group);
			const set = (next) => {
				field.prop({ checked: next === "Yes", indeterminate: !next });
				status.text(next ? __(next) : empty_label);
				clear.prop("disabled", !next);
			};
			set(value);
			field.on("change", () => {
				const next = field.prop("checked") ? "Yes" : "No";
				set(next);
				on_change(next);
			});
			clear.on("click", () => {
				field[0].focus();
				set("");
				on_change("");
			});
			return field;
		}
		if (attribute.kind === "number") {
			return $('<input type="number" step="any" class="form-control">')
				.attr({ "aria-label": label, placeholder: empty_label })
				.val(value)
				.on("change", (event) => on_change(event.currentTarget.value))
				.appendTo(parent);
		}
		const select = $('<select class="form-control">').attr("aria-label", label).appendTo(parent);
		$('<option value="">').text(empty_label).appendTo(select);
		for (const option of attribute.options || []) {
			$("<option>").val(option).text(option).appendTo(select);
		}
		if (value && !attribute.options?.includes(value)) {
			$("<option>").val(value).text(value).appendTo(select);
		}
		return select.val(value).on("change", (event) => on_change(event.currentTarget.value));
	}

	function display_value(attribute, value) {
		return attribute.kind === "check" ? __(value) : value;
	}

	function read_component_snapshot(raw) {
		const parts = raw && frappe.utils.is_json(raw) ? JSON.parse(raw) : [];
		return Array.isArray(parts) ? parts : [];
	}

	erpnext.sales_item_variants = {
		api,
		request_api,
		template_filters,
		value_control,
		display_value,
		read_component_snapshot,
	};
})();
