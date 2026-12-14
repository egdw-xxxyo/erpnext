DONE = "CMD-FO-DONE"
CANCEL = "CMD-FO-CANCEL"

COMMANDS = {
	DONE: ("Завершити етап", "Бобіни FO: підтвердити вимірювання"),
	CANCEL: ("Скасувати", "Бобіни FO: скинути вибір"),
}


def _reply(message, prompt=None, unit=None):
	return {
		"message": message,
		"prompt": prompt,
		**({"target_doctype": "Production Unit", "target_document": unit} if unit else {}),
	}


def _command(e):
	return e.scan_type == "command" and e.doc.barcode_id
