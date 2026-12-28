from collections import defaultdict

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.translate import get_user_lang
from frappe.utils import cstr, escape_html, flt, fmt_money, formatdate

from erpnext.selling.doctype.sales_order.recipient_groups import notification_users


def _visible_fields(meta, names):
	masked = {df.fieldname for df in meta.get_masked_fields()}
	return all(
		(df := meta.get_field(name)) and not df.permlevel and not df.get("mask") and name not in masked
		for name in names
	)


def _qty(value):
	return str(flt(value)).removesuffix(".0")


def _date(value):
	return formatdate(value) if value else "—"


def _item_changes(order, previous, lang):
	item_meta = frappe.get_meta("Sales Order Item")
	if not _visible_fields(order.meta, ("items",)) or not _visible_fields(item_meta, ("item_code", "qty")):
		return

	fields = {
		"delivery_date": (cstr, _date),
		"rate": (flt, lambda value: fmt_money(value, currency=order.currency)),
		"uom": (cstr, lambda value: _(value, lang=lang) if value else "—"),
	}
	visible = [name for name in fields if _visible_fields(item_meta, (name,))]
	# An item replacement is a removal and an addition, even when the row name is reused.
	old_items = {(row.name, row.item_code): row for row in previous.get("items", []) if row.item_code}
	for row in order.items:
		if not row.item_code:
			continue
		old = old_items.pop((row.name, row.item_code), None)
		if old is None:
			yield _("Added item {0} (quantity: {1})", lang=lang).format(row.item_code, _qty(row.qty))
		elif flt(old.qty) != flt(row.qty):
			yield _("Item {0}: quantity {1} → {2}", lang=lang).format(
				row.item_code, _qty(old.qty), _qty(row.qty)
			)
		if old:
			for fieldname in visible:
				normalize, format_value = fields[fieldname]
				if normalize(old.get(fieldname)) != normalize(row.get(fieldname)):
					yield _("Item {0}: {1} {2} → {3}", lang=lang).format(
						row.item_code,
						_(item_meta.get_label(fieldname), lang=lang),
						format_value(old.get(fieldname)),
						format_value(row.get(fieldname)),
					)
	for row in old_items.values():
		yield _("Removed item {0} (quantity: {1})", lang=lang).format(row.item_code, _qty(row.qty))


def _attachment_changes(order, previous, lang):
	for table, fieldname in (("bpaks", "bpak"), ("pallets", "pallet"), ("packages", "package")):
		df = order.meta.get_field(table)
		if not df or not _visible_fields(order.meta, (table,)):
			continue
		child_meta = frappe.get_meta(df.options)
		if not _visible_fields(child_meta, (fieldname,)):
			continue
		old_ids = {row.get(fieldname) for row in previous.get(table, []) if row.get(fieldname)}
		new_ids = {row.get(fieldname) for row in order.get(table, []) if row.get(fieldname)}
		label = _(child_meta.get_label(fieldname), lang=lang)
		for name in sorted(new_ids - old_ids):
			yield _("Attached {0}: {1}", lang=lang).format(label, name)
		for name in sorted(old_ids - new_ids):
			yield _("Removed {0}: {1}", lang=lang).format(label, name)


def _changes(order, previous, lang):
	yield from _item_changes(order, previous, lang)
	yield from _attachment_changes(order, previous, lang)
	for fieldname in (
		"customer",
		"transaction_date",
		"delivery_date",
		"customer_address",
		"shipping_address_name",
		"contact_person",
		"items_description",
		"title",
	):
		if cstr(previous.get(fieldname)) != cstr(order.get(fieldname)) and _visible_fields(
			order.meta, (fieldname,)
		):
			if fieldname == "delivery_date":
				yield _("Delivery date: {0} → {1}", lang=lang).format(
					_date(previous.delivery_date), _date(order.delivery_date)
				)
			else:
				yield _("Changed: {0}", lang=lang).format(_(order.meta.get_label(fieldname), lang=lang))


def notify_sales_order_updates(order):
	if not order.docstatus.is_submitted():
		return
	users = notification_users(order)
	if not users:
		return

	previous = order.flags.get("before_item_update") or order.get_doc_before_save()
	submitted = not previous or previous.docstatus == 0
	recipients = defaultdict(list)
	for user in users:
		if frappe.has_permission("Sales Order", "read", doc=order, user=user):
			recipients[get_user_lang(user)].append(user)

	for lang, users in recipients.items():
		details = []
		if submitted:
			title = _("Sales order {0} submitted", lang=lang).format(order.name)
		else:
			details = list(_changes(order, previous, lang))
			if not details:
				continue
			title = _("Sales order {0} updated", lang=lang).format(order.name)
			title = f"{title} · {details[0]}"

		# Keep the bell preview concise and supply the detailed changes in the notification.
		lines = details[:12]
		if len(details) > len(lines):
			lines.append(_("And {0} more changes", lang=lang).format(len(details) - len(lines)))
		description = "<ul>" + "".join(f"<li>{escape_html(line)}</li>" for line in lines) + "</ul>"
		enqueue_create_notification(
			users,
			{
				"type": "Alert",
				"document_type": order.doctype,
				"document_name": order.name,
				"from_user": frappe.session.user,
				"title": escape_html(title),
				"description": description if lines else "",
			},
		)
