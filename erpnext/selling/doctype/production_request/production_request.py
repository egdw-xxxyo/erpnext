import frappe
from frappe import _
from frappe.desk.form.save import set_local_name
from frappe.model.create_new import get_new_doc
from frappe.model.document import Document
from frappe.utils import cstr, escape_html, flt, now_datetime

from erpnext.controllers.item_variant import create_variant, get_variant, validate_item_variant_attributes
from erpnext.selling.doctype.sales_order.order_setup import prepare_draft_items
from erpnext.selling.doctype.sales_order.variant_selection import (
	ORDER,
	get_attribute_definitions,
	get_selection_attributes,
	get_template,
	get_template_attributes,
	is_existing_value,
	normalize_filters,
	number,
	variant_values,
)
from erpnext.utilities.regional import temporary_flag

DOCTYPE = "Production Request"
DRAFT = "Draft"
AWAITING_REPLY = "Awaiting Production Reply"
CHANGES_PROPOSED = "Changes Proposed"
FEASIBLE = "Feasible"
REJECTED = "Rejected"
CONFIRMED = "Confirmed"
ITEM_LINKED = "Item Linked"

SALES_ROLES = {"Sales User", "Sales Manager"}
PRODUCTION_ROLES = {"Manufacturing User", "Manufacturing Manager"}
GENERAL_ROLES = {"System Manager"}
SALES_EDITABLE = {DRAFT, CHANGES_PROPOSED, REJECTED}
DESCRIPTIONS = ("item_requirements", "component_requirements", "technical_requirements", "production_notes")
REQUEST_FIELDS = ("sales_order", "item_template", "qty", "description", *DESCRIPTIONS)
TRANSITIONS = {
	"Send to Production": (DRAFT, AWAITING_REPLY),
	"Resubmit Request": ((CHANGES_PROPOSED, REJECTED), AWAITING_REPLY),
	"Mark Feasible": (AWAITING_REPLY, FEASIBLE),
	"Revise Request": (FEASIBLE, CHANGES_PROPOSED),
	"Propose Changes": (AWAITING_REPLY, CHANGES_PROPOSED),
	"Reject Request": (AWAITING_REPLY, REJECTED),
	"Confirm Configuration": (FEASIBLE, CONFIRMED),
	"Link Item to Order": (CONFIRMED, ITEM_LINKED),
}
PRODUCTION_ACTIONS = {"Mark Feasible", "Propose Changes", "Reject Request"}


class ProductionRequest(Document):
	def onload(self):
		self.set_onload("can_edit_request", can_edit_request(self.status))
		self.set_onload("request_actions", allowed_actions(self.status))
		can_create_item = False
		if self.status == CONFIRMED:
			can_create_item = frappe.has_permission("Item", "create")
		self.set_onload("can_create_item_variant", can_create_item)

	def validate(self):
		before = self.get_doc_before_save()
		transition = frappe.flags.production_request_transition
		if not before:
			self.status = DRAFT
			self.item = None
			self.set("revisions", [])
			_check_draft_order(self.sales_order).check_permission("write")
			get_template(self.item_template)
		else:
			if self.sales_order != before.sales_order:
				frappe.throw(_("The Sales Order of a production request cannot be changed."))
			if self.item_template != before.item_template:
				frappe.throw(_("The item template of a production request cannot be changed."))
			if transition != self.name:
				self.status = before.status
				self.item = before.item
				self.set("revisions", [row.as_dict() for row in before.revisions])
			changed = any(self.get(field) != before.get(field) for field in REQUEST_FIELDS) or (
				attribute_values(self) != attribute_values(before)
			)
			if changed and not can_edit_request(before.status):
				frappe.throw(_("The configuration cannot be edited at this stage."), frappe.PermissionError)

		if flt(self.qty) <= 0:
			frappe.throw(_("Quantity must be greater than zero."))
		if not before or attribute_values(self) != attribute_values(before):
			self.set("request_attributes", normalized_request_attributes(self))

	def on_trash(self):
		if self.status != DRAFT:
			frappe.throw(_("Only draft production requests can be deleted."))


def _has_role(required):
	return frappe.session.user == "Administrator" or bool(
		set(frappe.get_roles()).intersection(required | GENERAL_ROLES)
	)


def can_edit_request(status):
	return (status in SALES_EDITABLE and _has_role(SALES_ROLES)) or (
		status == AWAITING_REPLY and _has_role(PRODUCTION_ROLES)
	)


def allowed_actions(status):
	actions = []
	for action, (source, _target) in TRANSITIONS.items():
		required = PRODUCTION_ROLES if action in PRODUCTION_ACTIONS else SALES_ROLES
		if status in (source if isinstance(source, tuple) else (source,)) and _has_role(required):
			actions.append(action)
	return actions


def attribute_values(doc):
	return [
		(row.attribute, row.attribute_value or "", row.proposed_value or "") for row in doc.request_attributes
	]


def requested_values(rows):
	return {attribute: proposal or value for attribute, value, proposal in rows if value or proposal}


def normalized_request_attributes(doc):
	template_attributes = get_template_attributes(get_template(doc.item_template, active=False))
	rows = {row.attribute: row for row in doc.request_attributes}
	if len(rows) != len(doc.request_attributes):
		frappe.throw(_("Each attribute can only be selected once."))
	definitions = template_attributes | get_attribute_definitions(rows.keys() - template_attributes.keys())
	result = []
	for name in dict.fromkeys([*template_attributes, *rows]):
		attribute = definitions.get(name)
		row = rows.get(name) or frappe._dict()
		if not attribute or attribute.disabled:
			frappe.throw(_("Select an active item attribute."))
		value = cstr(row.attribute_value).strip()
		proposal = cstr(row.proposed_value).strip()
		if value and not is_existing_value(attribute, value):
			frappe.throw(_("Select a valid option for {0}.").format(attribute.label))
		if len(proposal) > 140:
			frappe.throw(_("Enter a value of up to 140 characters for {0}.").format(attribute.label))
		if proposal and attribute.kind == "number" and number(proposal) is None:
			frappe.throw(_("Enter a valid number for {0}.").format(attribute.label))
		result.append({"attribute": name, "attribute_value": value, "proposed_value": proposal})
	return result


def configuration_summary(values):
	return "\n".join(f"{name}: {value}" for name, value in values.items() if value not in ("", None))


def _check_draft_order(name, *, for_update=False):
	order = frappe.get_doc(ORDER, name, for_update=for_update)
	if not order.docstatus.is_draft():
		frappe.throw(_("A production request can only add an item to a draft Sales Order."))
	return order


def _save_order_draft(doc):
	data = frappe.parse_json(doc)
	if not isinstance(data, dict) or data.get("doctype") != ORDER or data.get("docstatus") not in (None, 0):
		frappe.throw(_("Select a draft Sales Order."))
	if data.get("__islocal"):
		frappe.has_permission(ORDER, "create", throw=True)
		data = {**get_new_doc(ORDER, as_dict=True), **data, "order_wizard_step": 0}
	else:
		current = _check_draft_order(data["name"], for_update=True)
		current.check_permission("write")
		data["order_wizard_step"] = current.order_wizard_step
	prepare_draft_items(data)
	order = frappe.get_doc(data)
	set_local_name(order)
	with temporary_flag("saving_sales_order_wizard_step", True):
		order.save()
	return order


@frappe.whitelist(methods=["POST"])
def create_request(
	template: str,
	values: str | dict,
	qty: float = 1,
	sales_order: str | None = None,
	order_doc: str | dict | None = None,
	description: str | None = None,
):
	frappe.has_permission(DOCTYPE, "create", throw=True)
	if not _has_role(SALES_ROLES):
		raise frappe.PermissionError
	values = frappe.parse_json(values)
	attributes = get_selection_attributes(
		get_template(template), values.keys() if isinstance(values, dict) else ()
	)
	selections = normalize_filters(values, attributes)
	order = _save_order_draft(order_doc) if order_doc else _check_draft_order(sales_order, for_update=True)
	order.check_permission("write")
	request = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"sales_order": order.name,
			"item_template": template,
			"qty": qty,
			"description": description,
			"request_attributes": [
				{
					"attribute": name,
					"attribute_value": value if is_existing_value(attributes[name], value) else "",
					"proposed_value": "" if is_existing_value(attributes[name], value) else value,
				}
				for name, value in selections.items()
			],
		}
	).insert()
	return {"order": order.name, "request": request.name}


@frappe.whitelist(methods=["POST"])
def get_request_attributes(template: str, request: str | None = None, extra: list | str | None = None):
	if request:
		doc = frappe.get_doc(DOCTYPE, request, check_permission="read")
		if doc.item_template != template:
			frappe.throw(_("Select the item template of this production request."))
	else:
		frappe.has_permission(DOCTYPE, "create", throw=True)
	attributes = get_template_attributes(get_template(template, active=not request))
	names = frappe.parse_json(extra) or []
	definitions = attributes | get_attribute_definitions(set(names) - attributes.keys())
	return [definition | {"in_template": name in attributes} for name, definition in definitions.items()]


@frappe.whitelist(methods=["GET"])
def get_order_requests(sales_order: str):
	frappe.has_permission(ORDER, "read", sales_order, throw=True)
	if not frappe.has_permission(DOCTYPE, "read"):
		return []
	return frappe.get_list(
		DOCTYPE,
		filters={"sales_order": sales_order},
		fields=["name", "item_template", "status", "item", "qty"],
		page_length=0,
	)


@frappe.whitelist(methods=["POST"])
def prepare_item_variant(name: str):
	request = frappe.get_doc(DOCTYPE, name, check_permission="write")
	frappe.has_permission("Item", "create", throw=True)
	if request.status != CONFIRMED:
		frappe.throw(_("Confirm the production request before creating an item variant."))
	_check_draft_order(request.sales_order)
	template = get_template(request.item_template, active=False)
	if template.disabled or not template.has_variants or template.variant_based_on != "Item Attribute":
		frappe.throw(_("Select an active item template based on attributes."))

	selected = requested_values(attribute_values(request))
	if not selected:
		frappe.throw(_("Specify at least one attribute value in the production request."))
	attributes = get_template_attributes(template)
	missing = selected.keys() - attributes.keys()
	if missing:
		frappe.throw(
			_("Add the attributes {0} to the item template before creating the variant.").format(
				frappe.bold(", ".join(escape_html(attribute) for attribute in sorted(missing)))
			)
		)
	for attribute, value in selected.items():
		definition = attributes[attribute]
		if not is_existing_value(definition, value):
			frappe.throw(
				_(
					"Update the allowed values of attribute {0} to include {1} before creating the variant."
				).format(
					frappe.bold(escape_html(definition.label)),
					frappe.bold(escape_html(value)),
				)
			)
		if definition.kind == "number":
			selected[attribute] = format(number(value), "f")

	if existing := get_variant(template.name, selected):
		frappe.has_permission("Item", "read", existing, throw=True)
		return {"existing_item": existing}

	variant = create_variant(template.name, selected)
	validate_item_variant_attributes(variant, selected)
	return {"variant": variant.as_dict()}


@frappe.whitelist(methods=["POST"])
def apply_request_action(name: str, action: str, note: str = "", item: str | None = None):
	request = frappe.get_doc(DOCTYPE, name, for_update=True)
	request.check_permission("write")
	if action == "Link Item to Order" and request.status == ITEM_LINKED and item == request.item:
		frappe.has_permission(ORDER, "read", request.sales_order, throw=True)
		return request.status
	if action not in allowed_actions(request.status):
		frappe.throw(_("This action is unavailable at the current stage."), frappe.PermissionError)
	note = cstr(note).strip()
	if action in {"Propose Changes", "Reject Request"} and not note:
		frappe.throw(_("Enter a comment for the production request."))
	order = _check_draft_order(request.sales_order, for_update=action == "Link Item to Order")
	values = attribute_values(request)
	selected = requested_values(values)

	if action == "Link Item to Order":
		order.check_permission("write")
		variant = _sale_item(item, template=request.item_template)
		actual_values = variant_values(variant)
		definitions = get_attribute_definitions(selected)
		for attribute, value in selected.items():
			actual = actual_values.get(attribute)
			matches = actual == value
			if definitions[attribute].kind == "number" and actual is not None:
				matches = number(actual) == number(value)
			if not matches:
				frappe.throw(_("Item {0} does not match the selected configuration.").format(variant.name))
		request.item = variant.name
	request.status = TRANSITIONS[action][1]
	request.append(
		"revisions",
		{
			"decision": action,
			"recorded_by": frappe.session.user,
			"recorded_at": now_datetime(),
			"note": note,
			"configuration_summary": configuration_summary(
				{
					name: f"{value} → {proposal}" if value and proposal else proposal or value
					for name, value, proposal in values
				}
			),
			"request_details": request.description,
			"snapshot": frappe.as_json(
				{field: request.get(field) for field in REQUEST_FIELDS}
				| {"attributes": values, "item": request.item}
			),
		},
	)
	with temporary_flag("production_request_transition", request.name):
		request.save()
	if action == "Link Item to Order":
		order.append(
			"items",
			{
				"item_code": request.item,
				"qty": request.qty,
				"delivery_date": order.delivery_date,
				"production_request": request.name,
				"configuration_snapshot": frappe.as_json({"template": request.item_template}),
			},
		)
		order.save()
	return request.status


def _sale_item(item, *, template):
	doc = frappe.get_doc("Item", item, check_permission="read") if item else None
	if not doc or doc.disabled or not doc.is_sales_item or doc.has_variants:
		frappe.throw(_("Select an active sellable item or item variant."))
	if doc.variant_of != template:
		frappe.throw(_("Select a variant of the item template in this request."))
	return doc


def validate_order_configuration(doc, method=None):
	previous = doc.get_doc_before_save()
	old_items = {row.name: row for row in previous.items} if previous else {}
	linked = set()
	for row in doc.get("items") or []:
		old = old_items.get(row.name)
		if row.get("production_request"):
			_validate_request_item(doc, row, linked)
		if old and all(
			old.get(field) == row.get(field)
			for field in ("item_code", "configuration_snapshot", "production_request")
		):
			row.configuration_summary = old.configuration_summary
		else:
			snapshot = frappe.parse_json(row.get("configuration_snapshot"))
			if isinstance(snapshot, dict) and snapshot.get("template") and row.item_code:
				variant = _sale_item(row.item_code, template=snapshot["template"])
				values = variant_values(variant)
				row.configuration_snapshot = frappe.as_json(
					{"template": variant.variant_of, "values": values}
				)
				row.configuration_summary = configuration_summary(values)
			else:
				row.configuration_snapshot = None
				row.configuration_summary = None


def _validate_request_item(doc, row, linked):
	request = frappe.db.get_value(
		DOCTYPE, row.production_request, ["sales_order", "status", "item"], as_dict=True
	)
	if (
		not request
		or (request.sales_order, request.status, request.item) != (doc.name, ITEM_LINKED, row.item_code)
		or row.production_request in linked
	):
		frappe.throw(_("The production request must match one item in this Sales Order."))
	linked.add(row.production_request)


def validate_pending_requests(doc, method=None):
	pending = frappe.db.exists(
		DOCTYPE,
		{"sales_order": doc.name, "status": ["not in", [REJECTED, ITEM_LINKED]]},
	)
	if pending:
		frappe.throw(_("Resolve production request {0} before submitting the Sales Order.").format(pending))
