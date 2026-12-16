(() => {
	const prefix = "+38 (0";
	const example = "+38 (0__) ___-__-__";
	const error = "Enter the recipient phone in the format +38 (0XX) XXX-XX-XX.";

	function phone_key(value) {
		return ((value || "").replace(/[\s().-]/g, "").match(/^(?:\+?38|0038)?(0[0-9]{9})$/) || [])[1];
	}

	function format_tail(digits) {
		return (
			prefix +
			digits.slice(0, 2) +
			(digits.length > 2 ? `) ${digits.slice(2, 5)}` : "") +
			(digits.length > 5 ? `-${digits.slice(5, 7)}` : "") +
			(digits.length > 7 ? `-${digits.slice(7, 9)}` : "")
		);
	}

	function format(value) {
		const phone = phone_key(value);
		return phone ? format_tail(phone.slice(1)) : value;
	}

	function tail(value) {
		const digits = value.replace(/[^0-9]/g, "");
		if (value.startsWith("+")) {
			return digits.startsWith("38") ? digits.slice(2).replace(/^0/, "") : "";
		}
		return digits.replace(/^0038|^38(?=0[0-9]{9}$)/, "").replace(/^0/, "");
	}

	function attach(control) {
		const $input = control?.$input;
		if (!$input) return;
		const input = $input[0];
		if ($input.data("procurement-phone-mask")) return;
		$input.data("procurement-phone-mask", true);

		const get_input_value = control.get_input_value.bind(control);
		control.get_input_value = () => {
			const value = get_input_value();
			return value === prefix ? "" : value;
		};
		control.format_for_input = (value) => format(value) || "";
		$input.attr({ placeholder: example, inputmode: "tel", autocomplete: "tel" });
		control.set_formatted_input(control.value);

		const show_prefix = () => {
			if (input.value) return;
			input.value = prefix;
			input.setSelectionRange(prefix.length, prefix.length);
		};
		$input.on("focus.procurement-phone", show_prefix);
		if (input.matches(":focus")) show_prefix();
		$input.on("blur.procurement-phone", () => {
			if (input.value === prefix) input.value = "";
		});
		$input.on("keydown.procurement-phone", (event) => {
			const position = input.selectionStart;
			if (position !== input.selectionEnd || event.ctrlKey || event.metaKey || event.altKey) return;
			if (/^[0-9]$/.test(event.key)) {
				if (tail(input.value).length >= 9) event.preventDefault();
				else if (position < prefix.length) input.setSelectionRange(prefix.length, prefix.length);
			} else if (event.key === "Backspace") {
				if (position <= prefix.length) {
					event.preventDefault();
				} else {
					let cursor = position;
					while (cursor > prefix.length && /[^0-9]/.test(input.value[cursor - 1])) cursor--;
					input.setSelectionRange(cursor, cursor);
				}
			} else if (event.key === "Delete") {
				let cursor = Math.max(position, prefix.length);
				while (cursor < input.value.length && /[^0-9]/.test(input.value[cursor])) cursor++;
				input.setSelectionRange(cursor, cursor);
			}
		});
		$input.on("paste.procurement-phone", (event) => {
			const value = frappe.utils.get_clipboard_data(event).trim();
			if (phone_key(value)) {
				event.preventDefault();
				input.value = format(value);
				input.setSelectionRange(input.value.length, input.value.length);
				input.dispatchEvent(new Event("input", { bubbles: true }));
			} else if (/^(?:\+|00)/.test(value)) {
				event.preventDefault();
				frappe.show_alert({ message: __(error), indicator: "orange" });
			}
		});
		$input.on("input.procurement-phone", () => {
			const digits_before_cursor = tail(input.value.slice(0, input.selectionStart)).length;
			const formatted = format_tail(tail(input.value));
			if (input.value === formatted) return;
			input.value = formatted;
			let cursor = prefix.length;
			let digits = 0;
			while (cursor < formatted.length && digits < digits_before_cursor) {
				if (/[0-9]/.test(formatted[cursor])) digits++;
				cursor++;
			}
			input.setSelectionRange(cursor, cursor);
		});
	}

	erpnext.procurement_recipient_phone = { attach, format, key: phone_key, error };
})();
