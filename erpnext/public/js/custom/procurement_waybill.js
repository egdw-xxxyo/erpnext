(() => {
	if (erpnext.procurement_waybill) return;

	let methods_request;
	const bindings = new WeakMap();

	function get_methods() {
		methods_request ||= frappe
			.xcall(
				"erpnext.buying.doctype.consolidated_purchase_order.delivery.get_delivery_methods",
				{},
				"GET"
			)
			.catch((error) => {
				methods_request = null;
				throw error;
			});
		return methods_request;
	}

	function normalize(value) {
		return (value || "").replace(/[\s-]+/g, "").toUpperCase();
	}

	function matches(method, value) {
		return Boolean(method?.pattern && new RegExp(`^(?:${method.pattern})$`).test(value));
	}

	function configure(control, method) {
		control.set_description(method?.hint ? __(method.hint) : "");
		const $input = control.$input;
		if (!$input?.length) return;
		const input = $input[0];
		bindings.get(input)?.abort();
		$input.attr({
			placeholder: method?.example || "",
			inputmode: method?.numeric ? "numeric" : "text",
			pattern: method?.pattern || null,
			maxlength: method?.max_length ?? null,
		});
		if (!method?.pattern) return;
		const controller = new AbortController();
		bindings.set(input, controller);
		const { signal } = controller;
		const allowed = method.numeric ? /^[0-9]+$/ : /^[A-Z0-9]+$/;
		const can_insert = (text) => {
			const retained = input.value.length - (input.selectionEnd - input.selectionStart);
			return allowed.test(text) && retained + text.length <= method.max_length;
		};
		input.addEventListener(
			"beforeinput",
			(event) => {
				if (event.data && !can_insert(normalize(event.data))) event.preventDefault();
			},
			{ signal }
		);
		input.addEventListener(
			"input",
			() => {
				const value = normalize(input.value);
				if (value === input.value) return;
				const caret = normalize(input.value.slice(0, input.selectionStart)).length;
				input.value = value;
				input.setSelectionRange(caret, caret);
			},
			{ capture: true, signal }
		);
		input.addEventListener(
			"paste",
			(event) => {
				const pasted = normalize(frappe.utils.get_clipboard_data(event));
				// Process the normalized text before Frappe checks the raw clipboard length.
				event.preventDefault();
				event.stopImmediatePropagation();
				if (!can_insert(pasted)) {
					frappe.show_alert({ message: __(method.hint), indicator: "orange" });
					return;
				}
				input.setRangeText(pasted, input.selectionStart, input.selectionEnd, "end");
				input.dispatchEvent(new Event("input", { bubbles: true }));
			},
			{ capture: true, signal }
		);
	}

	erpnext.procurement_waybill = { configure, get_methods, matches, normalize };
})();
