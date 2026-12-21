# Вибір складу при розпакуванні

Файли — скрипти стану `unpacking` для підпотоків Workplace Script:

- `doukomplektuvannya-fo-unpacking.py.txt` → «Доукомплектування FO — Розпакування»
- `pakuvannya-unpacking.py.txt` → «Пакування — Розпакування»

Перша відсканована коробка пропонує склад (`return_target`, інакше поточний склад виробу), оператор може змінити.

Вмикати лише після деплою версії, де `unpack_to_staging` приймає `warehouse`: таблиця
`context_fields` не версіонується, тож поле одразу видно в застосунку.

1. Додати скрипт стану новою версією (v2) і зробити її типовою.
2. Додати рядок у `context_fields` обох підпотоків:

| Поле | Значення |
|---|---|
| key | `warehouse` |
| label | Склад |
| fieldtype / link_doctype | Link / Warehouse |
| show_in_app, app_editable, is_required | 1 |
| editable_in_states | `unpacking` |
| enter_state | `unpacking` |
| link_filters | `{"is_group": 0, "disabled": 0, "company": "kalheon"}` |
| link_order_by | `name asc` |

Відкат: типова версія v1 і видалити рядок `context_fields`.

Увімкнено на prod 2026-12-21: обидва підпотоки на v2, рядок `warehouse` додано.
