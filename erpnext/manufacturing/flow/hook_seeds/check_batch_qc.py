from erpnext.manufacturing.flow import batch_qc

HOOK = {
	"label": "Перевірити вхідний контроль партії",
	"events": ["Component"],
	"description": "Коли на етап сканують партію матеріалу, що проходить вхідний контроль, пускає її "
	"лише після контролю. Забраковану партію допускає тільки після повернення з браку. "
	"Матеріали без вхідного контролю не чіпає.",
}


def run(e):
	return batch_qc.check_usable(e.component)
