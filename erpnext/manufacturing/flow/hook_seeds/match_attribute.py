from erpnext.manufacturing.flow import batch_attributes

HOOK = {
	"label": "Звірити характеристику партії з виробом",
	"events": ["Component"],
	"params": [
		{
			"fieldname": "attribute",
			"label": "Attribute",
			"fieldtype": "Link",
			"options": "Item Attribute",
			"reqd": 1,
			"description": "Its value on the batch must match the same attribute of the item variant",
		}
	],
	"description": "Коли на етап сканують партію, порівнює її характеристику (наприклад, товщину) "
	"з таким самим атрибутом варіанта виробу. Якщо в партії чи у виробу значення немає — пропускає.",
}


def run(e):
	return batch_attributes.check_match(e.component, e.unit, e.params.attribute)
