# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt
"""Backend endpoints for the internal Employee Chat desk page.

Storage is deliberately compact: a `Chat Thread` aggregate holds the participant
list (child rows) and last-message metadata, while every message is a flat, raw
`Chat Message` row queried directly (no per-message document overhead, no form).

Privacy is enforced here, in every endpoint, via `_require_participant()` — the raw
`frappe.db` reads bypass the `permission_query_conditions` guards, so the endpoint is
the real gate. Realtime is delivered only to each participant's private `user:` room,
never site-wide.
"""

import json
import re
from urllib.parse import quote, unquote, urlparse

import frappe
from frappe import _
from frappe.utils import cint, now

from erpnext.access_control import sensitive
from erpnext.crm.notification_channels import sync_users, without_channels

URL_RE = re.compile(r"https?://[^\s<>\"']+")

# Report-style desk routes: /app/query-report/<name> and /app/report/<name>.
_REPORT_VIEWS = {"query-report", "report"}
# Desk routes that are neither a DocType nor a report — treated as generic pages.
_PAGE_VIEWS = {"dashboard", "dashboard-view", "kanban", "gantt", "calendar", "print"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_thread(thread):
	return frappe.get_doc("Chat Thread", thread)


def _require_participant(thread):
	"""Return the Chat Thread doc, or raise PermissionError if the current user is not a
	participant. Administrator is allowed through for support/debugging."""
	doc = _get_thread(thread)
	if frappe.session.user != "Administrator" and not doc.is_participant(frappe.session.user):
		frappe.throw(_("You are not a participant of this chat"), frappe.PermissionError)
	return doc


def _may_read_thread(thread_doc):
	"""Who counts as "in" a chat: any participant, and for a Document thread anyone who may read
	the referenced record (the same gate `open_document_thread` uses to let them join). Wider than
	`_require_participant`, which is about membership, not access."""
	me = frappe.session.user
	if me == "Administrator" or thread_doc.is_participant(me):
		return True
	return bool(
		thread_doc.thread_type == "Document"
		and thread_doc.reference_doctype
		and thread_doc.reference_name
		and not thread_doc.reference_removed
		and frappe.has_permission(thread_doc.reference_doctype, "read", doc=thread_doc.reference_name)
	)


def _require_read_thread(thread):
	doc = _get_thread(thread)
	if not _may_read_thread(doc):
		frappe.throw(_("You are not a participant of this chat"), frappe.PermissionError)
	return doc


def _may_manage_archive(thread_doc):
	"""Archiving is not a membership privilege — everyone with access to the chat may do it."""
	if _may_read_thread(thread_doc):
		return thread_doc
	frappe.throw(_("You are not allowed to archive this chat"), frappe.PermissionError)


def _require_writable(thread_doc):
	"""An archived Document thread is frozen — the record it belongs to is done with. Direct and
	group threads stay writable while archived; they just sit in the archived list. A deep-archived
	chat is frozen whatever its type: the zip is the source of truth and anything written to an
	unpacked copy would be dropped when the copy expires."""
	if thread_doc.is_deep_archived:
		frappe.throw(_("This chat is in the deep archive"), frappe.PermissionError)
	if thread_doc.thread_type == "Document" and thread_doc.is_archived:
		frappe.throw(_("This chat is archived and read-only"), frappe.PermissionError)
	return thread_doc


def _may_purge():
	"""Deleting a chat for everyone is a role-level right (see the `Chat Manager` role), not
	something a participant gets by taking part in the conversation. Checked without a doc on
	purpose — the doc-level hook would add a participation requirement."""
	return bool(frappe.has_permission("Chat Thread", "delete"))


def _is_read_only(thread_type, is_archived, is_deep_archived=0):
	if is_deep_archived:
		return 1
	return 1 if (thread_type == "Document" and is_archived) else 0


def _deep_archive_payload(row):
	"""What the clients may know about the archive: enough to draw the banner and the progress
	bar, never the path or the checksum."""
	return {
		"status": row.get("deep_archive_status") or "",
		"message_count": row.get("archived_message_count") or 0,
		"file_count": row.get("archived_file_count") or 0,
		"percent": row.get("restore_progress") or 0,
		"archived_on": str(row.get("deep_archived_on")) if row.get("deep_archived_on") else None,
		"expires_on": str(row.get("restore_expires_on")) if row.get("restore_expires_on") else None,
	}


def _participant_users(thread_doc):
	return [p.user for p in thread_doc.participants if p.user]


def _fanout(thread_doc, event, message, users=None):
	"""Emit a realtime event to each user's private room. Defaults to every participant;
	pass `users` to target a subset (e.g. only assignees of a Document thread's record)."""
	for user in users if users is not None else _participant_users(thread_doc):
		frappe.publish_realtime(event=event, message=message, user=user, after_commit=True)


def _assigned_users(reference_doctype, reference_name):
	"""Users assigned to a record (its `_assign` list). Empty when the record has no
	assignees or is gone."""
	if not reference_doctype or not reference_name:
		return set()
	try:
		raw = frappe.db.get_value(reference_doctype, reference_name, "_assign")
	except Exception:
		return set()
	try:
		return set(frappe.parse_json(raw) or [])
	except (ValueError, TypeError):
		return set()


def _notify_users(thread_doc, sender):
	"""Who gets a realtime notification for a new message: every participant, plus the sender so
	their own other tabs stay in sync. A Document thread is no different — its participant list
	(assignees and whoever joined or was added) is the audience."""
	return set(_participant_users(thread_doc)) | {sender}


def _append_participant(thread_doc, user, role="Member"):
	"""Add a participant row (not saved). Returns False when the user is already in."""
	if not user or thread_doc.is_participant(user):
		return False
	emp = frappe.db.get_value("Employee", {"user_id": user}, ["name", "employee_name"], as_dict=True)
	thread_doc.append(
		"participants",
		{
			"user": user,
			"employee": emp.name if emp else None,
			"employee_name": emp.employee_name if emp else None,
			"role": role,
		},
	)
	return True


def _thread_assignees(thread_doc):
	if thread_doc.thread_type != "Document" or thread_doc.reference_removed:
		return set()
	return _assigned_users(thread_doc.reference_doctype, thread_doc.reference_name)


def _sync_assignees(thread_doc):
	"""Everyone assigned to the record belongs to its chat. Adds the missing ones (not saved)
	and returns them; nobody is ever removed here — an unassigned person stays until they leave."""
	added = []
	for user in sorted(_thread_assignees(thread_doc)):
		if thread_doc.is_participant(user) or not frappe.db.exists("User", {"name": user, "enabled": 1}):
			continue
		_append_participant(thread_doc, user)
		added.append(user)
	return added


def _may_read_reference(thread_doc, user):
	return bool(
		thread_doc.reference_doctype
		and thread_doc.reference_name
		and not thread_doc.reference_removed
		and frappe.has_permission(
			thread_doc.reference_doctype, "read", doc=thread_doc.reference_name, user=user
		)
	)


def _default_group_title(users):
	return ", ".join(_user_name(u) for u in users)[:140]


def _user_name(user):
	return frappe.db.get_value("User", user, "full_name", cache=True) or user


def _preview_text(content_type, message, attach, is_encrypted=False, link_title=None):
	if is_encrypted:
		# The server cannot read the body — and must not store a hint about it either.
		return "🔒 " + _("Encrypted message")
	if content_type == "image":
		return "📷 " + _("Photo")
	if content_type == "audio":
		return "🎤 " + _("Audio")
	if content_type == "file":
		fname = (attach or "").split("/")[-1]
		return "📎 " + (fname or _("File"))
	if content_type == "link":
		return "🔗 " + (link_title or (message or "").strip() or _("Link"))
	return (message or "").strip()


def link_attachment_to_thread(file_url, thread):
	"""Point the uploaded File at the Chat Thread, so every attachment of a chat is
	reachable from the thread itself (attachment sidebar, chat overview) instead of
	floating unattached in Home/Attachments."""
	if not file_url:
		return
	name = frappe.db.get_value("File", {"file_url": file_url}, "name")
	if not name:
		return
	frappe.db.set_value(
		"File",
		name,
		{"attached_to_doctype": "Chat Thread", "attached_to_name": thread},
		update_modified=False,
	)


def _extra_file_urls(raw, limit=5):
	"""Sanitise the `extra_files` argument of send_message: a short list of local file urls."""
	if not raw:
		return []
	urls = frappe.parse_json(raw) if isinstance(raw, str) else raw
	if not isinstance(urls, list | tuple):
		return []
	out = []
	for url in urls:
		if isinstance(url, str) and url.startswith(("/files/", "/private/files/")):
			out.append(url)
	return out[:limit]


def _parse_link_data(raw):
	if not raw:
		return None
	if isinstance(raw, dict):
		return raw
	try:
		return json.loads(raw)
	except (ValueError, TypeError):
		return None


def _doctype_from_slug(slug):
	"""Desk routes a DocType as its scrubbed, hyphenated name ("Sales Order" → "sales-order").
	Resolve back to the real DocType name, or None if it isn't one."""
	if not slug:
		return None
	guess = frappe.unscrub(slug.replace("-", "_"))
	if frappe.db.exists("DocType", guess):
		return guess
	# Fallback for odd casing/naming — scan (only runs on the rare miss).
	for dt in frappe.get_all("DocType", pluck="name"):
		if frappe.scrub(dt).replace("_", "-") == slug:
			return dt
	return None


def _document_card(doctype, name):
	"""Title/subtitle/image for a record the current user may read, else None."""
	if not frappe.has_permission(doctype, "read", doc=name):
		return None
	meta = frappe.get_meta(doctype)
	title_field = meta.get_title_field()
	image_field = meta.image_field
	fields = ["name"]
	if title_field and title_field != "name":
		fields.append(title_field)
	if image_field:
		fields.append(image_field)
	rows = frappe.get_list(doctype, filters={"name": name}, fields=fields, limit=1)
	if not rows:
		return None
	row = rows[0]
	title = str((row.get(title_field) if title_field else None) or name)
	# Always surface the DocType and, when the record has a human title distinct from its
	# id, the id too — so the card reads "Item · R202ADV", not just a bare URL.
	subtitle = _(doctype) if title == str(name) else f"{_(doctype)} · {name}"
	return {
		"kind": "document",
		"doctype": doctype,
		"name": name,
		"title": title,
		"subtitle": subtitle,
		"image": row.get(image_field) if image_field else None,
	}


def _mark_removed(cards):
	"""Set `removed` on each document-kind card whose target record no longer exists.
	Batched: one existence query per distinct doctype. `cards` are mutated in place."""
	by_dt = {}
	for c in cards:
		if isinstance(c, dict) and c.get("kind") == "document" and c.get("doctype") and c.get("name"):
			by_dt.setdefault(c["doctype"], set()).add(c["name"])
	existing = {}
	for dt, names in by_dt.items():
		if not frappe.db.exists("DocType", dt):
			existing[dt] = set()
			continue
		existing[dt] = set(frappe.get_all(dt, filters={"name": ["in", list(names)]}, pluck="name"))
	for c in cards:
		if isinstance(c, dict) and c.get("kind") == "document" and c.get("doctype") and c.get("name"):
			c["removed"] = c["name"] not in existing.get(c["doctype"], set())


def _annotate_removed(payloads):
	"""Flag inline document link cards whose target has been deleted, so the client can
	badge them 'Removed'."""
	_mark_removed([p["link_data"] for p in payloads if isinstance(p.get("link_data"), dict)])
	return payloads


def _reference_card(doc):
	"""Header card for a Document thread's linked record. Live records resolve to a full
	card (with a URL to the form); a deleted record degrades to a ghost card built from the
	stored `reference_label`, flagged `removed`."""
	if not doc.reference_doctype or not doc.reference_name:
		return None
	if not doc.reference_removed:
		card = _document_card(doc.reference_doctype, doc.reference_name)
		if card:
			card[
				"url"
			] = f"/desk/{frappe.scrub(doc.reference_doctype).replace("_", "-")}/{quote(doc.reference_name)}"
			return card
	return {
		"kind": "document",
		"doctype": doc.reference_doctype,
		"name": doc.reference_name,
		"title": doc.reference_label or doc.reference_name,
		"subtitle": f"{_(doc.reference_doctype)} · {doc.reference_name}",
		"removed": True,
	}


@frappe.whitelist()
def resolve_link(url: str):
	"""Turn a desk URL into a link-card payload the chat renders.

	Understands `/app/<doctype>/<name>` (a record), `/app/<doctype>` (a list),
	`/app/query-report|report/<name>` and other `/app/<page>` routes. Anything whose path
	is not a desk (`/app/...`) route comes back as `kind:"external"` so the client just
	sends the raw text. Document cards are permission-checked — a link to a record you
	cannot read resolves to a bare URL, never a title leak.

	Note: we key off the URL path, not the host. The host is unreliable server-side
	(docker/reverse-proxy rewrites `request.host` and the site URL), so any `/app/...` link
	is treated as ours; the stored URL keeps its original host so it still opens correctly."""
	url = (url or "").strip()
	if not url:
		frappe.throw(_("No link given"))

	parsed = urlparse(url)
	path = parsed.path or ""
	segments = [unquote(s) for s in path.split("/") if s]
	# Expect ["app", <view>, <name?>]
	if len(segments) < 2 or segments[0] != "app":
		return {"kind": "external", "url": url}

	view = segments[1].lower()
	rest = segments[2] if len(segments) > 2 else None

	if view in _REPORT_VIEWS and rest:
		return {"kind": "report", "url": url, "name": rest, "title": rest, "subtitle": _("Report")}

	if view in _PAGE_VIEWS or (not _doctype_from_slug(segments[1]) and not rest):
		title = frappe.unscrub((rest or segments[1]).replace("-", "_"))
		return {"kind": "page", "url": url, "title": title, "subtitle": _("Page")}

	doctype = _doctype_from_slug(segments[1])
	if not doctype:
		return {"kind": "page", "url": url, "title": segments[1], "subtitle": _("Page")}

	if not rest:
		return {
			"kind": "list",
			"url": url,
			"doctype": doctype,
			"title": _(doctype),
			"subtitle": _("List"),
		}

	card = _document_card(doctype, rest)
	if not card:
		# No read access (or gone) — degrade to a plain URL card.
		return {"kind": "page", "url": url, "title": rest, "subtitle": _(doctype)}
	card["url"] = url
	return card


MAX_ENTITIES = 20
# Doctypes whose link in a message addresses a person — they are notified and, in a Document
# thread, brought into the chat.
_PERSON_DOCTYPES = ("Employee", "User")


def _stored_entities(raw):
	if not raw:
		return []
	try:
		rows = json.loads(raw) if isinstance(raw, str) else raw
	except (ValueError, TypeError):
		return []
	return rows if isinstance(rows, list) else []


def _parse_entities(raw, message):
	"""Sanitise the `entities` argument of send_message: document links laid over the text as
	`{offset, length, doctype, name}`. Offsets count UTF-16 code units — the unit the browser
	and the Android app index strings in — so the bounds are checked against that length."""
	size = len((message or "").encode("utf-16-le")) // 2
	rows = [r for r in _stored_entities(raw) if isinstance(r, dict)]
	out = []
	end = 0
	for r in sorted(rows, key=lambda r: cint(r.get("offset"))):
		offset, length = cint(r.get("offset")), cint(r.get("length"))
		doctype, name = r.get("doctype"), r.get("name")
		if length <= 0 or offset < end or offset + length > size:
			continue
		if not isinstance(doctype, str) or not isinstance(name, str):
			continue
		if not frappe.db.exists("DocType", doctype) or not frappe.db.exists(doctype, name):
			continue
		out.append({"offset": offset, "length": length, "doctype": doctype, "name": name})
		end = offset + length
		if len(out) >= MAX_ENTITIES:
			break
	return out


def _mentioned_users(entities):
	"""Users addressed by the person links of a message."""
	users = {e["name"] for e in entities if e["doctype"] == "User"}
	employees = [e["name"] for e in entities if e["doctype"] == "Employee"]
	if employees:
		users.update(
			u for u in frappe.get_all("Employee", filters={"name": ["in", employees]}, pluck="user_id") if u
		)
	return users


def _notify_mentions(thread_doc, sender, users, preview):
	"""A desk notification per mentioned person; `notification_push` mirrors it to their phone.
	Never allowed to fail the message that carries the mention."""
	if not users:
		return
	sender_name = frappe.bold(_user_name(sender))
	# A record's chat is named by what the record is: "Task Fix the pump", not a bare title.
	if thread_doc.thread_type == "Document":
		title = thread_doc.reference_label or thread_doc.reference_name
		where = f"{_(thread_doc.reference_doctype)} {frappe.bold(title)}" if title else ""
	else:
		title = thread_doc.title
		where = frappe.bold(title) if title else ""
	subject = (
		_("{0} mentioned you in the chat {1}").format(sender_name, where)
		if title
		else _("{0} mentioned you in a chat").format(sender_name)
	)
	about_record = thread_doc.thread_type == "Document" and not thread_doc.reference_removed
	for user in users:
		try:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"for_user": user,
					"from_user": sender,
					"type": "Mention",
					"subject": subject,
					"email_content": frappe.utils.escape_html(preview),
					"document_type": thread_doc.reference_doctype if about_record else None,
					"document_name": thread_doc.reference_name if about_record else None,
					"link": None if about_record else f"/app/employee-chat?thread={quote(thread_doc.name)}",
				}
			).insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Chat mention notification failed", message=frappe.get_traceback())


def _message_payload(row, name_cache=None):
	"""Shape a Chat Message row (dict or doc) into the payload the page renders."""
	name_cache = name_cache if name_cache is not None else {}

	def resolve_name(user):
		if user not in name_cache:
			name_cache[user] = _user_name(user)
		return name_cache[user]

	reactions = row.get("reactions")
	try:
		reactions = json.loads(reactions) if reactions else {}
	except (ValueError, TypeError):
		reactions = {}

	reply_preview = None
	if row.get("reply_to"):
		rt = frappe.db.get_value(
			"Chat Message",
			row["reply_to"],
			["sender", "content_type", "message", "attach", "link_data", "is_encrypted", "enc_iv"],
			as_dict=True,
		)
		if rt:
			reply_preview = {
				"name": row["reply_to"],
				"sender": rt.sender,
				"sender_name": resolve_name(rt.sender),
				"content_type": rt.content_type,
				"is_encrypted": rt.is_encrypted,
			}
			if rt.is_encrypted:
				# No server-side preview is possible; ship the ciphertext and let the
				# recipient's browser shorten it after decryption.
				reply_preview["ciphertext"] = rt.message
				reply_preview["enc_iv"] = rt.enc_iv
				reply_preview["text"] = ""
			else:
				rt_title = (_parse_link_data(rt.link_data) or {}).get("title")
				reply_preview["text"] = _preview_text(
					rt.content_type, rt.message, rt.attach, link_title=rt_title
				)[:120]

	return {
		"name": row.get("name"),
		"thread": row.get("thread"),
		"sender": row.get("sender"),
		"sender_name": resolve_name(row.get("sender")),
		"content_type": row.get("content_type") or "text",
		"message": row.get("message") or "",
		"attach": row.get("attach"),
		"link_data": _parse_link_data(row.get("link_data")),
		"reply_to": row.get("reply_to"),
		"reply_preview": reply_preview,
		"reactions": reactions,
		"entities": _stored_entities(row.get("entities")),
		"is_encrypted": row.get("is_encrypted") or 0,
		"enc_iv": row.get("enc_iv"),
		"enc_version": row.get("enc_version") or 0,
		"creation": str(row.get("creation")),
	}


# ---------------------------------------------------------------------------
# Threads
# ---------------------------------------------------------------------------


_THREAD_FIELDS = [
	"name",
	"thread_type",
	"title",
	"image",
	"is_secret",
	"last_message_on",
	"last_message_preview",
	"last_sender",
	"reference_doctype",
	"reference_name",
	"reference_label",
	"is_archived",
	"reference_removed",
	"disable_archive",
	"disable_deep_archive",
	"is_deep_archived",
	"deep_archive_status",
	"deep_archived_on",
	"archived_message_count",
	"archived_file_count",
	"restore_progress",
	"restore_expires_on",
]


def _thread_row(t, me, last_read, can_purge):
	"""Decorate a Chat Thread row for the list: participants, title, the user's own read cursor
	and unread count. `is_member` is 0 for a Document thread the user only reads."""
	parts = frappe.get_all(
		"Chat Participant",
		filters={"parenttype": "Chat Thread", "parent": t["name"]},
		fields=["user", "employee_name", "role", "last_read_on", "muted"],
	)
	# Someone with neither WhatsApp nor the mobile app only sees a message at the desk.
	unreachable = without_channels([p.user for p in parts])
	images = dict(
		frappe.get_all(
			"User",
			filters={"name": ["in", [p.user for p in parts]]},
			fields=["name", "user_image"],
			as_list=True,
		)
	)
	for p in parts:
		p.image = images.get(p.user)
		# Not everyone has an Employee record; a participant is never shown as a bare login.
		p.employee_name = p.employee_name or _user_name(p.user)
		p.no_channels = 1 if p.user in unreachable else 0
	t["participants"] = parts
	mine = next((p for p in parts if p.user == me), None)
	t["is_member"] = 1 if mine else 0
	t["muted"] = mine.muted if mine else 0
	# The client needs its own read cursor to place the "New messages" divider and
	# scroll to the first unread message on open.
	t["my_last_read"] = str(last_read) if last_read else None
	others = [p for p in parts if p.user != me]
	if t["thread_type"] == "Direct" and others:
		o = others[0]
		t["display_title"] = o.employee_name or _user_name(o.user)
		t["other_user"] = o.user
	elif t["thread_type"] == "Document":
		t["display_title"] = t["reference_label"] or (
			f"{t['reference_doctype']}: {t['reference_name']}"
			if t["reference_doctype"]
			else _("Document chat")
		)
		t["other_user"] = None
	else:
		t["display_title"] = t["title"] or ", ".join(p.employee_name or p.user for p in others)
		t["other_user"] = None

	t["unread"] = 0
	if mine:
		unread_filters = [
			["Chat Message", "thread", "=", t["name"]],
			["Chat Message", "sender", "!=", me],
		]
		if last_read:
			unread_filters.append(["Chat Message", "creation", ">", last_read])
		t["unread"] = frappe.db.count("Chat Message", unread_filters)
	t["read_only"] = _is_read_only(t["thread_type"], t["is_archived"], t["is_deep_archived"])
	t["can_purge"] = can_purge
	t["deep_archive"] = _deep_archive_payload(t)
	return t


@frappe.whitelist()
def get_threads():
	"""Threads the current user participates in, newest-activity first, each with a
	preview, the other participant(s), and an unread count."""
	me = frappe.session.user
	names = frappe.get_all(
		"Chat Participant",
		filters={"parenttype": "Chat Thread", "user": me},
		fields=["parent", "last_read_on"],
	)
	last_read = {r.parent: r.last_read_on for r in names}
	if not last_read:
		return []

	threads = frappe.get_all(
		"Chat Thread",
		filters={"name": ["in", list(last_read.keys())]},
		fields=_THREAD_FIELDS,
		order_by="last_message_on desc",
	)

	# One role check for the whole list — the per-thread gate still runs inside purge_thread.
	can_purge = 1 if _may_purge() else 0

	for t in threads:
		_thread_row(t, me, last_read[t["name"]], can_purge)

	return sensitive.hide_locked_previews(threads)


@frappe.whitelist()
def create_thread(
	participant_users: str | list,
	thread_type: str = "Direct",
	title: str | None = None,
	is_secret: int = 0,
	thread_keys: str | dict | None = None,
):
	"""Create (or, for direct threads, reuse) a chat thread. `participant_users` is a JSON
	list of user emails; the current user is always added.

	Passing only the current user opens their personal notes. For a secret thread the caller
	also passes `thread_keys` — the thread key already
	wrapped for each participant in the creator's browser. Server-side we only file them."""
	if isinstance(participant_users, str):
		participant_users = frappe.parse_json(participant_users)
	is_secret = int(is_secret or 0)

	me = frappe.session.user
	requested_users = {u for u in (participant_users or []) if u}
	users = sorted(requested_users | {me})
	self_chat = thread_type == "Direct" and not is_secret and requested_users == {me}
	if len(users) < 2 and not self_chat:
		frappe.throw(_("Pick at least one other person to chat with"))

	if thread_type == "Direct" and len(users) > 2:
		thread_type = "Group"
	if thread_type == "Group":
		# A group always has a name; a client that sent none gets one made of its people.
		title = (title or "").strip() or _default_group_title(users)

	if is_secret:
		from erpnext.crm import chat_crypto

		missing = [u for u in users if not chat_crypto.is_enrolled(u)]
		if missing:
			frappe.throw(_("These people have not enabled secret chats yet: {0}").format(", ".join(missing)))

	if thread_type == "Direct":
		from erpnext.crm.doctype.chat_thread.chat_thread import make_dedup_key

		existing = frappe.db.exists("Chat Thread", {"dedup_key": make_dedup_key(users, is_secret)})
		if existing:
			return {"name": existing, "existing": True, "is_secret": is_secret}

	doc = frappe.new_doc("Chat Thread")
	doc.thread_type = thread_type
	doc.is_secret = is_secret
	if self_chat:
		doc.title = _("Personal notes")
	elif thread_type == "Group":
		doc.title = title
	for u in users:
		_append_participant(doc, u, "Admin" if u == me else "Member")
	doc.insert(ignore_permissions=True)

	if is_secret and thread_keys:
		from erpnext.crm import chat_crypto

		chat_crypto.grant_thread_key(doc.name, thread_keys)

	return {"name": doc.name, "existing": False, "is_secret": is_secret}


@frappe.whitelist()
def open_document_thread(reference_doctype: str, reference_name: str):
	"""Open the single canonical chat about a specific record. There is one thread per record,
	readable by everyone who may read the record. It is created by its first message: until
	then `draft` is 1 and `name` is empty.

	Opening does not join: the participants are the record's assignees plus whoever wrote in
	the chat, was added or was mentioned. `thread` is the list row (same shape as
	`get_threads`) so a reader who is not a participant can still render it."""
	if not frappe.has_permission(reference_doctype, "read", doc=reference_name):
		frappe.throw(_("You do not have access to this document"))

	me = frappe.session.user
	doc = _find_document_thread(reference_doctype, reference_name)
	if doc:
		if _sync_assignees(doc):
			doc.save(ignore_permissions=True)
		mine = next((p for p in doc.participants if p.user == me), None)
		row = frappe.get_all("Chat Thread", filters={"name": doc.name}, fields=_THREAD_FIELDS)[0]
		_thread_row(row, me, mine.last_read_on if mine else None, 1 if _may_purge() else 0)
		return {
			"name": doc.name,
			"existing": True,
			"draft": 0,
			"is_member": 1 if mine else 0,
			"thread": row,
		}

	# Nothing is stored until the first message: a chat nobody wrote in is not a chat.
	draft = _new_document_thread(reference_doctype, reference_name)
	row = dict.fromkeys(_THREAD_FIELDS)
	row.update(
		{
			"thread_type": "Document",
			"is_secret": 0,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"reference_label": draft.reference_label,
			"is_archived": 0,
			"reference_removed": 0,
			"disable_archive": 0,
			"disable_deep_archive": 0,
			"is_deep_archived": 0,
		}
	)
	_thread_row(row, me, None, 0)
	return {"name": None, "existing": False, "draft": 1, "is_member": 0, "thread": row}


def _find_document_thread(reference_doctype, reference_name):
	from erpnext.crm.doctype.chat_thread.chat_thread import document_dedup_key

	existing = frappe.db.exists(
		"Chat Thread", {"dedup_key": document_dedup_key(reference_doctype, reference_name)}
	)
	return frappe.get_doc("Chat Thread", existing) if existing else None


def _new_document_thread(reference_doctype, reference_name):
	"""The unsaved Document thread of a record."""
	card = _document_card(reference_doctype, reference_name)
	doc = frappe.new_doc("Chat Thread")
	doc.thread_type = "Document"
	doc.is_secret = 0
	doc.reference_doctype = reference_doctype
	doc.reference_name = reference_name
	doc.reference_label = (card or {}).get("title") or reference_name
	_sync_assignees(doc)
	return doc


def _document_thread_for_message(reference_doctype, reference_name):
	"""The record's chat, created now: the first message is what brings it into being."""
	if not reference_doctype or not reference_name:
		frappe.throw(_("Nothing to send"))
	if not frappe.has_permission(reference_doctype, "read", doc=reference_name):
		frappe.throw(_("You do not have access to this document"))
	doc = _find_document_thread(reference_doctype, reference_name)
	if doc:
		return doc
	doc = _new_document_thread(reference_doctype, reference_name)
	try:
		doc.insert(ignore_permissions=True)
	except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
		# Two people sent the first message at once: the other one's thread wins.
		frappe.db.rollback()
		doc = _find_document_thread(reference_doctype, reference_name)
	return doc


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_messages(thread: str, before: str | None = None, limit: int = 50, after: str | None = None):
	"""Keyset-paginated message history (oldest-first in the returned batch). Pass the
	`creation` of the oldest loaded message as `before` to page backwards, or of a recent
	one as `after` to fetch what arrived (or changed) since."""
	doc = _require_read_thread(thread)
	# A deep-archived chat holds nothing until it is unpacked; hand back an empty history so the
	# client draws the archive banner instead of an empty conversation.
	if doc.is_deep_archived:
		from erpnext.crm import chat_archive

		if doc.deep_archive_status != "Restored":
			return []
		chat_archive.touch(thread)
	filters = [["Chat Message", "thread", "=", thread]]
	if before:
		filters.append(["Chat Message", "creation", "<", before])
	if after:
		filters.append(["Chat Message", "creation", ">=", after])

	rows = frappe.db.get_all(
		"Chat Message",
		filters=filters,
		fields=[
			"name",
			"thread",
			"sender",
			"content_type",
			"message",
			"attach",
			"link_data",
			"reply_to",
			"reactions",
			"entities",
			"is_encrypted",
			"enc_iv",
			"enc_version",
			"creation",
		],
		order_by="creation asc" if after else "creation desc",
		limit=int(limit),
	)
	if not after:
		rows.reverse()
	name_cache = {}
	return _annotate_removed([_message_payload(r, name_cache) for r in rows])


@frappe.whitelist()
def search_messages(thread: str, txt: str, limit: int = 100):
	"""Messages of one chat whose text contains `txt`, newest first. A secret chat cannot be
	searched here — the server only holds ciphertext — and a packed one has no rows."""
	doc = _require_read_thread(thread)
	txt = (txt or "").strip()
	if len(txt) < 2 or doc.is_secret:
		return []
	if doc.is_deep_archived and doc.deep_archive_status != "Restored":
		return []
	like = "%" + txt.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
	rows = frappe.db.get_all(
		"Chat Message",
		filters=[
			["Chat Message", "thread", "=", thread],
			["Chat Message", "is_encrypted", "=", 0],
			["Chat Message", "message", "like", like],
		],
		fields=["name", "sender", "content_type", "message", "creation"],
		order_by="creation desc",
		limit=min(cint(limit) or 100, 200),
	)
	for row in rows:
		row["sender_name"] = _user_name(row["sender"]) if row["sender"] else ""
		row["creation"] = str(row["creation"])
	return rows


@frappe.whitelist()
def send_message(
	thread: str | None = None,
	message: str | None = None,
	content_type: str = "text",
	attach: str | None = None,
	link_data: str | dict | None = None,
	reply_to: str | None = None,
	is_encrypted: int = 0,
	enc_iv: str | None = None,
	extra_files: str | list | None = None,
	entities: str | list | None = None,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
):
	"""Insert a message, update the thread's last-message metadata, and push it to every
	participant's private room.

	In a secret thread `message` must already be ciphertext produced in the sender's
	browser. Plaintext is rejected outright rather than stored — a client-side bug must
	not be able to leak a body into the database. A `link` card in a secret thread carries
	its payload inside the encrypted `message`, so `link_data` stays empty there.

	`entities` are document links over the text. A link to a person is a mention: they are
	notified, and in a Document thread they join the chat. Writing in a Document thread joins
	the sender too."""
	if thread:
		doc = _require_writable(_require_read_thread(thread))
	else:
		doc = _require_writable(_document_thread_for_message(reference_doctype, reference_name))
		thread = doc.name
	is_encrypted = int(is_encrypted or 0)

	link = _parse_link_data(link_data)
	link_title = link.get("title") if link else None

	if doc.is_secret:
		if not is_encrypted or not enc_iv:
			frappe.throw(_("This chat only accepts encrypted messages"))
		if not (message or "").strip():
			frappe.throw(_("Nothing to send"))
		# Never persist a cleartext card in a secret thread — it belongs in the ciphertext.
		link = None
	else:
		if is_encrypted:
			frappe.throw(_("This chat is not a secret chat"))
		if content_type == "text" and not (message or "").strip():
			frappe.throw(_("Nothing to send"))
		if content_type in ("image", "audio", "file") and not attach:
			frappe.throw(_("Nothing to send"))
		if content_type == "link":
			if not link or not link.get("url"):
				frappe.throw(_("Nothing to send"))
			# Keep the URL in `message` too, so URL scanning / the Links tab still work.
			message = link["url"]

	me = frappe.session.user
	# The server cannot see a secret body, so it cannot vouch for offsets into it.
	ents = [] if doc.is_secret or content_type != "text" else _parse_entities(entities, message)
	mentioned = _mentioned_users(ents) - {me}
	if doc.thread_type == "Document":
		joined = bool(_sync_assignees(doc))
		joined = _append_participant(doc, me) or joined
		for user in sorted(mentioned):
			if doc.is_participant(user):
				continue
			if not _may_read_reference(doc, user):
				frappe.throw(_("{0} has no access to this document").format(_user_name(user)))
			joined = _append_participant(doc, user) or joined
		if joined:
			doc.save(ignore_permissions=True)
	else:
		mentioned &= set(_participant_users(doc))

	msg = frappe.get_doc(
		{
			"doctype": "Chat Message",
			"thread": thread,
			"sender": me,
			"content_type": content_type,
			"message": message or "",
			"attach": attach,
			"link_data": json.dumps(link) if link else None,
			"reply_to": reply_to,
			"entities": json.dumps(ents) if ents else None,
			"is_encrypted": is_encrypted,
			"enc_iv": enc_iv,
			"enc_version": 1 if is_encrypted else 0,
		}
	)
	msg.insert(ignore_permissions=True)
	if attach:
		link_attachment_to_thread(attach, thread)
	# Files the message references but does not carry in `attach` — in a secret thread the
	# encrypted preview's url lives inside the ciphertext, so the server would never find it
	# again (and could not delete it on purge) unless the sender names it here.
	for url in _extra_file_urls(extra_files):
		link_attachment_to_thread(url, thread)

	preview = _preview_text(content_type, message, attach, is_encrypted=is_encrypted, link_title=link_title)
	frappe.db.set_value(
		"Chat Thread",
		thread,
		{"last_message_on": msg.creation, "last_message_preview": preview[:140], "last_sender": me},
		update_modified=False,
	)

	payload = _message_payload(msg.as_dict())
	notify_users = _notify_users(doc, me)
	_fanout(doc, "chat_message", payload, users=notify_users)
	# A mention has its own, more specific notification — one push per person, not two.
	_push_new_message(doc, msg, me, notify_users - mentioned)
	_notify_mentions(doc, me, mentioned, preview)
	return payload


@frappe.whitelist()
def mark_read(thread: str, upto: str | None = None):
	"""Advance the current user's read cursor for a thread; notify others (seen ticks).

	`upto` (a message creation timestamp) marks read only up to a specific message — used
	by progressive read-on-scroll so messages still below the fold stay unread. The cursor
	only ever moves forward, so an out-of-order call (e.g. scrolling back up) can't un-read
	newer messages. With no `upto` the whole thread is marked read as of now."""
	doc = _require_read_thread(thread)
	me = frappe.session.user
	name = frappe.db.get_value(
		"Chat Participant", {"parenttype": "Chat Thread", "parent": thread, "user": me}, "name"
	)
	if not name:
		return
	ts = upto or now()
	current = frappe.db.get_value("Chat Participant", name, "last_read_on")
	if current and str(current) >= str(ts):
		# Never move the cursor backwards.
		return {"last_read_on": str(current)}
	frappe.db.set_value("Chat Participant", name, "last_read_on", ts, update_modified=False)
	# Everyone but the reader: a seen tick is news to the other side only. Sending it back to
	# the reader let a client that reacts to the event by marking the thread read drive itself
	# in a circle — mark_read, chat_seen, mark_read — which is what flooded the Android app
	# with hundreds of requests a minute.
	_fanout(
		doc,
		"chat_seen",
		{"thread": thread, "user": me, "last_read_on": ts},
		users=[u for u in _participant_users(doc) if u != me],
	)
	return {"last_read_on": str(ts)}


@frappe.whitelist()
def set_muted(thread: str, muted: int):
	"""Mute/unmute a thread for the current user only — it silences the notification
	sound, nothing else (the thread still updates and still counts as unread)."""
	_require_read_thread(thread)
	name = frappe.db.get_value(
		"Chat Participant",
		{"parenttype": "Chat Thread", "parent": thread, "user": frappe.session.user},
		"name",
	)
	if not name:
		return {}
	muted = 1 if int(muted or 0) else 0
	frappe.db.set_value("Chat Participant", name, "muted", muted, update_modified=False)
	return {"muted": muted}


@frappe.whitelist()
def set_archived(thread: str, archived: int):
	"""Archive/unarchive a chat for everyone. Archived chats move to their own collapsed
	section; a Document thread additionally becomes read-only (see `_require_writable`).

	`reference_removed` is left alone: a thread archived because its record was deleted keeps
	its "Removed" badge even after someone unarchives it."""
	doc = _may_manage_archive(_get_thread(thread))
	archived = 1 if int(archived or 0) else 0
	if archived and doc.disable_archive:
		# A chat a Chat Manager pinned to the active list (see `set_archive_policy`). Returning one
		# from the archive stays possible — the policy may well be what someone just switched on.
		frappe.throw(_("This chat is protected from archiving"))
	if not archived and doc.is_deep_archived:
		# Un-archiving would put a chat with no content back in the active list.
		frappe.throw(_("Return this chat from the deep archive first"))
	# `is_archived` is read_only in the schema — write it the same way on_reference_deleted does.
	# `archived_on` is what the age-based deep archive job measures from.
	frappe.db.set_value(
		"Chat Thread",
		thread,
		{"is_archived": archived, "archived_on": now() if archived else None},
		update_modified=False,
	)
	payload = {
		"thread": thread,
		"is_archived": archived,
		"read_only": _is_read_only(doc.thread_type, archived, doc.is_deep_archived),
	}
	_fanout(doc, "chat_thread_archived", payload)
	return payload


@frappe.whitelist()
def set_archive_policy(
	thread: str, disable_archive: int | None = None, disable_deep_archive: int | None = None
):
	"""Pin a chat out of the archive lifecycle: `disable_archive` keeps it in the active list,
	`disable_deep_archive` keeps its content in the database. Both stop the nightly jobs
	(`auto_archive_entity_chats`, `auto_deep_archive`) as well as the buttons.

	A `Chat Manager` decision, not a participant one — the same right that lets someone pack or
	destroy a chat decides which chats are exempt. Pass only the flags you want to change.

	Switching a flag on never moves a chat that is already archived; it only stops it going
	further."""
	doc = _may_manage_archive(_get_thread(thread))
	if not _may_purge():
		frappe.throw(_("You are not allowed to change the archive policy"), frappe.PermissionError)

	values = {}
	if disable_archive is not None:
		values["disable_archive"] = 1 if int(disable_archive) else 0
	if disable_deep_archive is not None:
		values["disable_deep_archive"] = 1 if int(disable_deep_archive) else 0
	if values:
		frappe.db.set_value("Chat Thread", thread, values, update_modified=False)
		doc.reload()

	payload = {
		"thread": thread,
		"disable_archive": doc.disable_archive,
		"disable_deep_archive": doc.disable_deep_archive,
	}
	_fanout(doc, "chat_archive_policy", payload)
	return payload


@frappe.whitelist()
def purge_thread(thread: str):
	"""Delete an archived chat for good: every message, every attachment (including generated
	thumbnails and encrypted blobs), the wrapped thread keys and the thread itself.

	Two gates, deliberately different: `_may_manage_archive` says you have business with this
	chat, `_may_purge` says you are trusted to destroy it (the `Chat Manager` role)."""
	from erpnext.crm import chat_archive

	doc = _may_manage_archive(_get_thread(thread))
	if not doc.is_archived:
		frappe.throw(_("Only an archived chat can be removed"))
	if not _may_purge():
		frappe.throw(_("You are not allowed to remove chats"), frappe.PermissionError)
	if doc.deep_archive_status in ("Packing", "Restoring"):
		frappe.throw(_("The chat archive is busy — try again in a minute"))

	# The participant rows die with the parent, so capture the audience before deleting.
	users = _participant_users(doc)

	for name in _thread_file_names(thread):
		try:
			frappe.delete_doc("File", name, ignore_permissions=True, force=True, delete_permanently=True)
		except Exception:
			# One unreachable blob must not strand the rest of the purge.
			frappe.log_error(title="Chat purge: could not delete file", message=frappe.get_traceback())

	# Sweep anything that appeared (or was linked) while we were deleting.
	from frappe.utils.file_manager import remove_all

	remove_all("Chat Thread", thread, from_delete=True, delete_permanently=True)

	frappe.db.delete("Chat Message", {"thread": thread})
	frappe.db.delete("Chat Thread Key", {"thread": thread})
	chat_archive.drop_zip(thread)
	frappe.delete_doc("Chat Thread", thread, ignore_permissions=True, force=True, delete_permanently=True)

	for user in users:
		frappe.publish_realtime(
			event="chat_thread_purged", message={"thread": thread}, user=user, after_commit=True
		)
	return {"ok": True, "thread": thread}


@frappe.whitelist()
def deep_archive_thread(thread: str):
	"""Pack an archived chat into its zip and drop the originals (see erpnext.crm.chat_archive).

	Same trust level as removing a chat — the content leaves the database either way — so it takes
	the `Chat Manager` role on top of access to the chat itself."""
	from erpnext.crm import chat_archive

	doc = _may_manage_archive(_get_thread(thread))
	if not doc.is_archived:
		frappe.throw(_("Only an archived chat can be moved to the deep archive"))
	if doc.disable_deep_archive:
		frappe.throw(_("This chat is protected from the deep archive"))
	if not _may_purge():
		frappe.throw(_("You are not allowed to move chats to the deep archive"), frappe.PermissionError)
	if not chat_archive.claim(thread, "", "Packing"):
		frappe.throw(_("The chat archive is busy — try again in a minute"))

	frappe.enqueue(
		"erpnext.crm.chat_archive.pack",
		queue="long",
		timeout=3600,
		enqueue_after_commit=True,
		job_id=f"chat-pack::{thread}",
		deduplicate=True,
		thread=thread,
	)
	return {"thread": thread, "status": "Packing"}


@frappe.whitelist()
def restore_deep_archive(thread: str):
	"""Unpack a deep-archived chat for everyone, temporarily. Open to anyone who may read the
	chat — the archive is a storage decision, not a permission boundary."""
	from erpnext.crm import chat_archive

	doc = _require_read_thread(thread)
	if not doc.is_deep_archived:
		return get_deep_archive_state(thread)
	if doc.deep_archive_status == "Restored":
		chat_archive.touch(thread)
		return get_deep_archive_state(thread)
	# "Failed" is a retryable state: the failing job rolls its transaction back, so a retry
	# starts from the same untouched zip (this is the path the banner's Retry button takes).
	if not chat_archive.claim(thread, "Archived", "Restoring") and not chat_archive.claim(
		thread, "Failed", "Restoring"
	):
		# Someone else got there first — the client just follows the same progress events.
		return get_deep_archive_state(thread)

	frappe.enqueue(
		"erpnext.crm.chat_archive.restore",
		queue="long",
		timeout=3600,
		enqueue_after_commit=True,
		job_id=f"chat-restore::{thread}",
		deduplicate=True,
		thread=thread,
		requested_by=frappe.session.user,
	)
	return get_deep_archive_state(thread)


@frappe.whitelist()
def leave_deep_archive(thread: str):
	"""Take a chat out of the deep archive for good: the content stays in the database and the zip
	is deleted, leaving an ordinary archived chat that can be unarchived like any other.

	Same trust level as packing it in the first place — the archive stops being the safety copy —
	so it takes the `Chat Manager` role on top of access to the chat.

	A chat that is not unpacked yet is unpacked first: the restore job finishes the job for us."""
	from erpnext.crm import chat_archive

	doc = _may_manage_archive(_get_thread(thread))
	if not doc.is_deep_archived:
		return get_deep_archive_state(thread)
	if not _may_purge():
		frappe.throw(_("You are not allowed to return chats from the deep archive"), frappe.PermissionError)
	if doc.deep_archive_status == "Packing":
		frappe.throw(_("The chat archive is busy — try again in a minute"))
	if doc.deep_archive_status == "Restoring":
		# A restore is already running; it was started without `promote`, so the caller has to ask
		# again once it lands. The button stays disabled until then.
		return get_deep_archive_state(thread)

	if doc.deep_archive_status == "Restored":
		chat_archive.leave_deep_archive(thread)
		return get_deep_archive_state(thread)

	if not chat_archive.claim(thread, "Archived", "Restoring") and not chat_archive.claim(
		thread, "Failed", "Restoring"
	):
		return get_deep_archive_state(thread)

	frappe.enqueue(
		"erpnext.crm.chat_archive.restore",
		queue="long",
		timeout=3600,
		enqueue_after_commit=True,
		job_id=f"chat-restore::{thread}",
		deduplicate=True,
		thread=thread,
		requested_by=frappe.session.user,
		promote=True,
	)
	return get_deep_archive_state(thread)


@frappe.whitelist()
def get_deep_archive_state(thread: str):
	"""Archive state for the banner and the progress bar; also the client's polling endpoint
	while a job runs (a Document-thread reader who never joined gets no realtime room)."""
	from erpnext.crm import chat_archive

	doc = _require_read_thread(thread)
	if doc.deep_archive_status == "Restored":
		chat_archive.touch(thread)
		doc.reload()
	payload = _deep_archive_payload(doc.as_dict())
	payload["thread"] = thread
	payload["is_deep_archived"] = doc.is_deep_archived
	payload["read_only"] = _is_read_only(doc.thread_type, doc.is_archived, doc.is_deep_archived)
	return payload


def _thread_file_names(thread):
	"""Every File belonging to a thread: the ones linked to it, the ones only referenced by a
	message (older rows predate `link_attachment_to_thread`), and their thumbnails."""
	names = list(
		frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Chat Thread", "attached_to_name": thread},
			pluck="name",
		)
	)
	urls = [u for u in frappe.get_all("Chat Message", filters={"thread": thread}, pluck="attach") if u]
	for url in set(urls):
		names += frappe.get_all("File", filters={"file_url": url}, pluck="name")

	seen = list(dict.fromkeys(names))
	# Thumbnails are separate File rows cached on the source (see chat_media.ensure_thumbnail);
	# for small images the thumbnail url is the original, which is already in the list.
	for name in list(seen):
		thumb_url = frappe.db.get_value("File", name, "thumbnail_url")
		if thumb_url:
			seen += frappe.get_all("File", filters={"file_url": thumb_url}, pluck="name")
	return list(dict.fromkeys(seen))


@frappe.whitelist()
def set_reaction(message: str, emoji: str):
	"""Add the current user's reaction to a message and broadcast the new reaction map."""
	return _mutate_reaction(message, emoji, add=True)


@frappe.whitelist()
def clear_reaction(message: str, emoji: str):
	"""Remove the current user's reaction from a message."""
	return _mutate_reaction(message, emoji, add=False)


def _mutate_reaction(message, emoji, add):
	thread = frappe.db.get_value("Chat Message", message, "thread")
	if not thread:
		frappe.throw(_("Message not found"))
	doc = _require_writable(_require_read_thread(thread))
	me = frappe.session.user

	raw = frappe.db.get_value("Chat Message", message, "reactions")
	try:
		reactions = json.loads(raw) if raw else {}
	except (ValueError, TypeError):
		reactions = {}

	users = set(reactions.get(emoji, []))
	if add:
		users.add(me)
	else:
		users.discard(me)
	if users:
		reactions[emoji] = sorted(users)
	else:
		reactions.pop(emoji, None)

	frappe.db.set_value("Chat Message", message, "reactions", json.dumps(reactions), update_modified=False)
	_fanout(doc, "chat_reaction", {"thread": thread, "message": message, "reactions": reactions})
	return reactions


@frappe.whitelist()
def typing(thread: str):
	"""Ephemeral typing indicator — notify the other participants, no DB write."""
	doc = _require_writable(_require_read_thread(thread))
	me = frappe.session.user
	for user in _participant_users(doc):
		if user != me:
			frappe.publish_realtime(event="chat_typing", message={"thread": thread, "user": me}, user=user)


# ---------------------------------------------------------------------------
# Participants / directory
# ---------------------------------------------------------------------------


@frappe.whitelist()
def get_thread_info(thread: str, limit: int = 200):
	"""Everything the chat overview shows: title, participants and the thread's shared
	content — attachments (images / files) and links.

	In a secret thread the bodies are ciphertext, so nothing can be classified here:
	the attachment rows and the recent text rows are shipped as-is and the browser
	splits them once decrypted."""
	doc = _require_read_thread(thread)
	if doc.deep_archive_status == "Restored":
		from erpnext.crm import chat_archive

		chat_archive.touch(thread)
	limit = int(limit)
	me = frappe.session.user
	assignees = _thread_assignees(doc)

	participants = []
	for p in doc.participants:
		participants.append(
			{
				"user": p.user,
				"name": p.employee_name or _user_name(p.user),
				"employee": p.employee,
				"role": p.role,
				"is_me": p.user == me,
				"is_assignee": 1 if p.user in assignees else 0,
				"image": frappe.db.get_value("User", p.user, "user_image"),
			}
		)

	others = [p for p in participants if not p["is_me"]]
	if doc.thread_type == "Direct" and others:
		display_title = others[0]["name"]
	elif doc.thread_type == "Document":
		display_title = doc.reference_label or (
			f"{doc.reference_doctype}: {doc.reference_name}" if doc.reference_doctype else _("Document chat")
		)
	else:
		display_title = doc.title or ", ".join(p["name"] for p in others)

	fields = [
		"name",
		"thread",
		"sender",
		"content_type",
		"message",
		"attach",
		"link_data",
		"is_encrypted",
		"enc_iv",
		"creation",
	]

	attachments = frappe.db.get_all(
		"Chat Message",
		filters=[
			["Chat Message", "thread", "=", thread],
			["Chat Message", "attach", "is", "set"],
		],
		fields=fields,
		order_by="creation desc",
		limit=limit,
	)

	name_cache = {}
	for row in attachments:
		row["sender_name"] = (
			name_cache.setdefault(row["sender"], _user_name(row["sender"])) if row["sender"] else ""
		)
		if not row["is_encrypted"]:
			meta = frappe.db.get_value(
				"File", {"file_url": row["attach"]}, ["file_name", "file_size"], as_dict=True
			)
			row["file_name"] = (meta.file_name if meta else None) or (row["attach"] or "").split("/")[-1]
			row["file_size"] = meta.file_size if meta else None
		row["creation"] = str(row["creation"])

	links = []
	if doc.is_secret:
		# Ciphertext — hand the recent text messages over and let the page scan them.
		rows = frappe.db.get_all(
			"Chat Message",
			filters=[
				["Chat Message", "thread", "=", thread],
				["Chat Message", "content_type", "=", "text"],
			],
			fields=fields,
			order_by="creation desc",
			limit=limit,
		)
		for row in rows:
			row["sender_name"] = (
				name_cache.setdefault(row["sender"], _user_name(row["sender"])) if row["sender"] else ""
			)
			row["creation"] = str(row["creation"])
		links = rows
	else:
		rows = frappe.db.get_all(
			"Chat Message",
			filters=[
				["Chat Message", "thread", "=", thread],
				["Chat Message", "message", "like", "%http%"],
			],
			fields=fields,
			order_by="creation desc",
			limit=limit,
		)
		for row in rows:
			sender_name = (
				name_cache.setdefault(row["sender"], _user_name(row["sender"])) if row["sender"] else ""
			)
			if row.get("content_type") == "link":
				# A shared card — surface its title/kind, not a bare URL.
				card = _parse_link_data(row.get("link_data")) or {}
				links.append(
					{
						"url": card.get("url") or (row.get("message") or ""),
						"title": card.get("title"),
						"kind": card.get("kind"),
						"doctype": card.get("doctype"),
						"name": card.get("name"),
						"message": row["name"],
						"sender_name": sender_name,
						"creation": str(row["creation"]),
					}
				)
				continue
			for url in URL_RE.findall(row["message"] or ""):
				links.append(
					{
						"url": url,
						"message": row["name"],
						"sender_name": sender_name,
						"creation": str(row["creation"]),
					}
				)

	_mark_removed(links)

	me_row = next((p for p in doc.participants if p.user == me), None)

	return {
		"thread": thread,
		"thread_type": doc.thread_type,
		"is_member": 1 if me_row else 0,
		"can_add": 1 if (me_row and doc.thread_type == "Document") else 0,
		"can_leave": 1 if (me_row and doc.thread_type == "Document" and me not in assignees) else 0,
		"muted": me_row.muted if me_row else 0,
		"title": doc.title,
		"image": doc.image,
		"display_title": display_title,
		"is_secret": doc.is_secret,
		"participants": participants,
		"attachments": attachments,
		"links": links,
		"reference_doctype": doc.reference_doctype,
		"reference_name": doc.reference_name,
		"reference_label": doc.reference_label,
		"is_archived": doc.is_archived,
		"is_deep_archived": doc.is_deep_archived,
		"disable_archive": doc.disable_archive,
		"disable_deep_archive": doc.disable_deep_archive,
		"read_only": _is_read_only(doc.thread_type, doc.is_archived, doc.is_deep_archived),
		"can_purge": 1 if _may_purge() else 0,
		"deep_archive": _deep_archive_payload(doc.as_dict()),
		"reference_removed": doc.reference_removed,
		"reference_card": _reference_card(doc),
	}


@frappe.whitelist()
def rename_thread(thread: str, title: str):
	"""Rename a group chat (admins only). Direct chats are named after the other person."""
	doc = _require_participant(thread)
	if doc.thread_type != "Group":
		frappe.throw(_("Only a group chat can be renamed"))
	_require_admin(doc)
	title = (title or "").strip()
	if not title:
		frappe.throw(_("A group chat needs a name"))
	doc.title = title
	doc.save(ignore_permissions=True)
	_fanout(doc, "chat_message", {"thread": thread, "system": True})
	return {"title": doc.title}


@frappe.whitelist()
def set_thread_image(thread: str, image: str | None = None):
	"""Set or clear the picture of a group chat (admins only). `image` is the url of a file
	the caller has just uploaded; it is filed under the thread like any other chat file."""
	doc = _require_participant(thread)
	if doc.thread_type != "Group":
		frappe.throw(_("Only a group chat can have a picture"))
	_require_admin(doc)
	image = (image or "").strip() or None
	if image:
		if not image.startswith(("/files/", "/private/files/")):
			frappe.throw(_("Upload the picture first"))
		link_attachment_to_thread(image, thread)
	doc.image = image
	doc.save(ignore_permissions=True)
	_fanout(doc, "chat_message", {"thread": thread, "system": True})
	return {"image": doc.image}


@frappe.whitelist()
def set_participant_role(thread: str, user: str, role: str):
	"""Make a participant of a group an admin, or take that back (admins only). A group is
	never left without an admin."""
	doc = _require_participant(thread)
	if doc.thread_type != "Group":
		frappe.throw(_("Only a group chat has admins"))
	_require_admin(doc)
	if role not in ("Admin", "Member"):
		frappe.throw(_("Unknown role"))
	row = next((p for p in doc.participants if p.user == user), None)
	if not row:
		frappe.throw(_("{0} is not in this chat").format(_user_name(user)))
	if row.role == role:
		return {"role": role}
	if role == "Member" and not any(p.role == "Admin" and p.user != user for p in doc.participants):
		frappe.throw(_("A group chat needs at least one admin"))
	row.role = role
	doc.save(ignore_permissions=True)
	_fanout(doc, "chat_message", {"thread": thread, "system": True})
	return {"role": role}


@frappe.whitelist()
def search_employees(txt: str | None = None):
	"""People to start a chat with, for the new-chat and add-people pickers.

	The chat is keyed on `User`, not `Employee`, so the list is every enabled internal
	(System User) login — not only staff who happen to have an Employee record with
	`user_id` filled. Website/portal accounts and the built-ins are excluded so the
	picker never offers a customer. Employee name/department decorate a row when the
	user has an Employee, otherwise the user's own full name is used.

	The return shape is unchanged (`user_id`, `employee_name`, `department`, `image`,
	`secret_ready`) so the client pickers need no change."""
	filters = [
		["User", "enabled", "=", 1],
		["User", "user_type", "=", "System User"],
		["User", "name", "not in", ["Administrator", "Guest", frappe.session.user]],
	]
	or_filters = None
	if txt:
		like = "%" + txt + "%"
		or_filters = [
			["User", "full_name", "like", like],
			["User", "name", "like", like],
		]
	users = frappe.get_all(
		"User",
		filters=filters,
		or_filters=or_filters,
		fields=["name", "full_name", "user_image"],
		order_by="full_name asc",
		limit=50,
	)
	if not users:
		return []

	emails = [u.name for u in users]
	# One lookup for the Employee decoration instead of one per row.
	emp_by_user = {
		e.user_id: e
		for e in frappe.get_all(
			"Employee",
			filters={"user_id": ["in", emails]},
			fields=["user_id", "employee_name", "department", "image"],
		)
	}
	# The secret-chat picker needs to know who can receive an encrypted thread key.
	enrolled = set(frappe.get_all("Chat Encryption Key", pluck="user"))

	rows = []
	for u in users:
		emp = emp_by_user.get(u.name)
		rows.append(
			{
				"user_id": u.name,
				"employee_name": (emp.employee_name if emp else None) or u.full_name or u.name,
				"department": emp.department if emp else None,
				"image": (emp.image if emp else None) or u.user_image,
				"secret_ready": 1 if u.name in enrolled else 0,
			}
		)
	return rows


# ---------------------------------------------------------------------------
# Push notifications (FCM)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def register_fcm_token(token: str, device_label: str | None = None, platform: str = "android"):
	"""Register (or reassign) a device's FCM token to the current user. Keyed by token, not
	user+device — a token seen again (reinstall, re-login as someone else on the same phone)
	just moves the existing row rather than accumulating duplicates."""
	token = (token or "").strip()
	if not token:
		frappe.throw(_("No token given"))
	me = frappe.session.user
	existing = frappe.db.get_value("FCM Device Token", {"token": token}, "name")
	values = {
		"user": me,
		"platform": platform or "android",
		"device_label": device_label,
		"registered_on": now(),
	}
	if existing:
		frappe.db.set_value("FCM Device Token", existing, values, update_modified=False)
	else:
		frappe.get_doc({"doctype": "FCM Device Token", "token": token, **values}).insert(
			ignore_permissions=True
		)
	sync_users([me])
	return {"ok": True}


@frappe.whitelist()
def unregister_fcm_token(token: str):
	"""Best-effort cleanup on logout — stop pushing to a token the client no longer holds."""
	token = (token or "").strip()
	if token:
		owner = frappe.db.get_value("FCM Device Token", {"token": token}, "user")
		frappe.db.delete("FCM Device Token", {"token": token})
		sync_users([owner])
	return {"ok": True}


def _push_new_message(thread_doc, msg, sender, notify_users):
	"""Queue a push to every notified participant's devices, except the sender's own. Runs
	after commit, off the request thread — push is an enhancement, never allowed to slow down
	or fail sending the message itself."""
	recipients = [u for u in notify_users if u != sender]
	if not recipients:
		return
	tokens = frappe.get_all("FCM Device Token", filters={"user": ["in", recipients]}, pluck="token")
	if not tokens:
		return
	title = thread_doc.title or _user_name(sender)
	body = (
		sensitive.protected_push_text()
		if sensitive.is_protected_doctype(thread_doc.reference_doctype)
		else _preview_text(msg.content_type, msg.message, msg.attach, is_encrypted=msg.is_encrypted)
	)
	frappe.enqueue(
		"erpnext.crm.page.employee_chat.employee_chat._send_fcm_push",
		queue="short",
		enqueue_after_commit=True,
		tokens=tokens,
		title=title,
		body=body,
		data={"thread": thread_doc.name, "type": "chat_message", "open_tab": "chat"},
	)


def _send_fcm_push(tokens, title, body, data):
	"""Actually call Firebase. Needs `firebase-admin` installed and `fcm_service_account_json`
	(path to a Firebase service-account key file) set in site_config.json — neither is required
	for the app to function, so both are missing on a fresh site and this silently no-ops."""
	try:
		import firebase_admin
		from firebase_admin import credentials, messaging
	except ImportError:
		frappe.logger("fcm").info("firebase_admin not installed, skipping push")
		return

	key_path = frappe.conf.get("fcm_service_account_json")
	if not key_path:
		return

	if not firebase_admin._apps:
		firebase_admin.initialize_app(credentials.Certificate(key_path))

	for i in range(0, len(tokens), 500):  # FCM's multicast cap per call
		batch = tokens[i : i + 500]
		message = messaging.MulticastMessage(
			notification=messaging.Notification(title=title, body=body),
			# default (normal) priority waits for a Doze maintenance window — minutes on an idle phone
			android=messaging.AndroidConfig(priority="high"),
			data={k: str(v) for k, v in data.items()},
			tokens=batch,
		)
		try:
			resp = messaging.send_each_for_multicast(message)
		except Exception:
			frappe.log_error(title="FCM push failed", message=frappe.get_traceback())
			continue
		# Tokens Firebase reports as dead (uninstalled/expired) — stop retrying them.
		dead = [
			batch[idx]
			for idx, r in enumerate(resp.responses)
			if not r.success and r.exception and "Unregistered" in str(r.exception)
		]
		if dead:
			frappe.db.delete("FCM Device Token", {"token": ["in", dead]})
			frappe.db.commit()  # nosemgrep


def _require_admin(thread_doc):
	me = frappe.session.user
	if me == "Administrator":
		return
	row = next((p for p in thread_doc.participants if p.user == me), None)
	if not row or row.role != "Admin":
		frappe.throw(_("Only a group admin can do that"), frappe.PermissionError)


@frappe.whitelist()
def add_participant(thread: str, user: str, thread_key: str | dict | None = None):
	"""Add someone to a group (admins) or to a record's chat (any participant — the newcomer
	must be able to read the record). In a secret group the caller's browser must also pass
	`thread_key` — the thread key re-wrapped for the newcomer. Without it they would join
	a thread they cannot read."""
	doc = _require_participant(thread)
	if doc.thread_type == "Document":
		if not frappe.db.exists("User", {"name": user, "enabled": 1}):
			frappe.throw(_("User {0} not found").format(user))
		if not _may_read_reference(doc, user):
			frappe.throw(_("{0} has no access to this document").format(_user_name(user)))
	elif doc.thread_type == "Group":
		_require_admin(doc)
	else:
		frappe.throw(_("Can only add people to a group chat"))
	if doc.is_participant(user):
		return {"ok": True}

	if doc.is_secret:
		from erpnext.crm import chat_crypto

		if not chat_crypto.is_enrolled(user):
			frappe.throw(_("{0} has not enabled secret chats yet").format(user))
		if not thread_key:
			frappe.throw(_("A thread key is required to add someone to a secret chat"))
		if isinstance(thread_key, str):
			thread_key = frappe.parse_json(thread_key)
		chat_crypto.grant_thread_key(thread, [dict(thread_key, user=user)])

	_append_participant(doc, user)
	doc.save(ignore_permissions=True)
	_fanout(doc, "chat_message", {"thread": thread, "system": True})
	return {"ok": True}


@frappe.whitelist()
def leave_thread(thread: str):
	"""Step out of a record's chat: it disappears from the user's list and stops notifying
	them. The history stays readable from the record for as long as they may read it. An
	assignee cannot leave — being assigned is what puts them in the chat."""
	doc = _require_participant(thread)
	me = frappe.session.user
	if doc.thread_type != "Document":
		frappe.throw(_("Only a chat about a document can be left"))
	if me in _thread_assignees(doc):
		frappe.throw(_("You are assigned to this document and cannot leave its chat"))
	doc.participants = [p for p in doc.participants if p.user != me]
	doc.save(ignore_permissions=True)
	_fanout(doc, "chat_message", {"thread": thread, "system": True}, users=[*_participant_users(doc), me])
	return {"ok": True}


def _mention_rank(query, values):
	"""0 exact, 1 a field starts with the query, 2 a word inside a field does, 3 anywhere."""
	best = 4
	for value in values:
		value = (value or "").lower()
		if not value:
			continue
		if value == query:
			return 0
		if value.startswith(query):
			best = min(best, 1)
		elif any(w.startswith(query) for w in re.split(r"[\s.@_\-]+", value)):
			best = min(best, 2)
		elif query in value:
			best = min(best, 3)
	return best


@frappe.whitelist()
def search_mentions(txt: str | None = None, thread: str | None = None):
	"""People for the `@` typeahead, best match first. Matches the login, the first, middle
	and last name, the full name and the shortname; the people already in `thread` win ties.
	An employee is linked as `Employee`, a login without one as `User`."""
	me = frappe.session.user
	query = (txt or "").strip().lower()
	present = set(_participant_users(_require_read_thread(thread))) if thread else set()

	users = {
		u.name: u
		for u in frappe.get_all(
			"User",
			filters={
				"enabled": 1,
				"user_type": "System User",
				"name": ["not in", ["Administrator", "Guest", me]],
			},
			fields=["name", "full_name", "user_image"],
		)
	}
	fields = ["name", "user_id", "employee_name", "first_name", "middle_name", "last_name", "department"]
	has_shortname = frappe.db.has_column("Employee", "shortname")
	if has_shortname:
		fields.append("shortname")
	fields.append("image")

	rows = []
	seen = set()
	for e in frappe.get_all(
		"Employee", filters={"status": "Active", "user_id": ["in", list(users)]}, fields=fields
	):
		if e.user_id in seen:
			continue
		seen.add(e.user_id)
		shortname = e.get("shortname")
		rows.append(
			{
				"doctype": "Employee",
				"name": e.name,
				"user": e.user_id,
				"label": e.employee_name or users[e.user_id].full_name or e.user_id,
				"sub": " · ".join(v for v in (shortname, e.department) if v),
				"image": e.image or users[e.user_id].user_image,
				"_match": [
					e.user_id,
					e.first_name,
					e.middle_name,
					e.last_name,
					e.employee_name,
					shortname,
				],
			}
		)
	for name, u in users.items():
		if name in seen:
			continue
		rows.append(
			{
				"doctype": "User",
				"name": name,
				"user": name,
				"label": u.full_name or name,
				"sub": name,
				"image": u.user_image,
				"_match": [name, u.full_name],
			}
		)

	ranked = []
	for r in rows:
		rank = _mention_rank(query, r.pop("_match")) if query else 3
		if rank < 4:
			ranked.append((rank, 0 if r["user"] in present else 1, r["label"].lower(), r))
	ranked.sort(key=lambda x: x[:3])
	return [r for *_key, r in ranked[:8]]


@frappe.whitelist()
def remove_participant(thread: str, user: str):
	doc = _require_participant(thread)
	if doc.thread_type != "Group":
		frappe.throw(_("Can only remove people from a group chat"))
	_require_admin(doc)
	rest = [p for p in doc.participants if p.user != user]
	if not any(p.role == "Admin" for p in rest):
		frappe.throw(_("A group chat needs at least one admin"))
	doc.participants = rest
	doc.save(ignore_permissions=True)
	if doc.is_secret:
		from erpnext.crm import chat_crypto

		chat_crypto.drop_thread_keys(thread, user)
	return {"ok": True}
