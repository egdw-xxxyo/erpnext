import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from erpnext.manufacturing.flow import actions, buttons, counted, hook_params

STAGE_FIELDS = (
	"branch",
	"stage_name",
	"operation",
	"needs_workstation",
	"inspection",
	"inspection_template",
	"inspection_every",
)
BRANCH_FIELDS = ("branch_name", "tracks", "merge_operation")
HOOK_FIELDS = ("operation", "event", "action", "params")
LIVE_UNIT_STATUSES = ("In Work", "Under Repair", "Ready", "Merged", "Manufactured")


class ProcessRoute(Document):
	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.manufacturing.doctype.process_route_bom.process_route_bom import ProcessRouteBOM
		from erpnext.manufacturing.doctype.process_route_branch.process_route_branch import (
			ProcessRouteBranch,
		)
		from erpnext.manufacturing.doctype.process_route_button.process_route_button import (
			ProcessRouteButton,
		)
		from erpnext.manufacturing.doctype.process_route_hook.process_route_hook import ProcessRouteHook
		from erpnext.manufacturing.doctype.process_route_stage.process_route_stage import (
			ProcessRouteStage,
		)

		boms: DF.Table[ProcessRouteBOM]
		description: DF.SmallText | None
		route_name: DF.Data
		branches: DF.Table[ProcessRouteBranch]
		stage_buttons: DF.Table[ProcessRouteButton]
		stage_hooks: DF.Table[ProcessRouteHook]
		previous_version: DF.Link | None
		stages: DF.Table[ProcessRouteStage]
		status: DF.Literal["Draft", "Active", "Archived"]
		version: DF.Int

	def autoname(self):
		self.version = (
			max(
				frappe.get_all("Process Route", filters={"route_name": self.route_name}, pluck="version")
				or [0]
			)
			+ 1
		)
		self.name = f"{self.route_name} v{self.version}"

	def validate(self):
		self.validate_operations()
		self.validate_branches()
		self.validate_inspections()
		self.validate_hooks()
		self.validate_buttons()
		self.validate_boms()
		self.validate_locked_stages()

	def branch_of(self, operation):
		return next((row.branch or "" for row in self.stages if row.operation == operation), None)

	def validate_operations(self):
		operations = [row.operation for row in self.stages]
		repeated = sorted({operation for operation in operations if operations.count(operation) > 1})
		if repeated:
			frappe.throw(
				_(
					"An operation can be only one stage: {0}. For parallel lines create a separate operation per line, for example «Print housing» and «Print lid»"
				).format(", ".join(repeated))
			)

	def validate_branches(self):
		names = [row.branch_name for row in self.branches]
		if len(set(names)) < len(names):
			frappe.throw(_("Branch names must differ"))
		[
			frappe.throw(_("Row {0}: the route has no branch {1}").format(row.idx, row.branch))
			for row in self.stages
			if row.branch and row.branch not in names
		]
		[self.validate_join(row) for row in self.branches]

	def validate_join(self, branch):
		target = self.branch_of(branch.merge_operation)
		if target is None:
			frappe.throw(
				_("Branch {0} joins at {1}, which is not a stage of the route").format(
					branch.branch_name, branch.merge_operation
				)
			)
		if branch.tracks not in (actions.UNIT, actions.QUANTITY) and target:
			frappe.throw(_("Branch {0} can join only the main line").format(branch.branch_name))
		into_count = target and self.branch_row(target).tracks == actions.QUANTITY
		if into_count and branch.tracks != actions.QUANTITY:
			frappe.throw(
				_("Branch {0} has numbers and cannot join branch {1}, which only counts pieces").format(
					branch.branch_name, target
				)
			)
		if target and not into_count and self.branch_row(target).tracks != "Unit":
			frappe.throw(_("Nothing can join branch {0}").format(target))
		if branch.branch_name in self.downstream(target):
			frappe.throw(_("Branch {0} joins itself").format(branch.branch_name))

	def tracks_of(self, operation):
		branch = self.branch_of(operation)
		return self.branch_row(branch).tracks if branch else actions.UNIT

	def branch_row(self, name):
		return next(row for row in self.branches if row.branch_name == name)

	def downstream(self, branch, seen=()):
		if not branch or branch in seen:
			return [branch] if branch else []
		return [
			branch,
			*self.downstream(self.branch_of(self.branch_row(branch).merge_operation), (*seen, branch)),
		]

	def validate_inspections(self):
		[
			frappe.throw(_("Row {0}: choose what is measured").format(row.idx))
			for row in self.stages
			if row.inspection and not row.inspection_template
		]
		[
			frappe.throw(_("Row {0}: inspect every unit or every Nth, N from 1").format(row.idx))
			for row in self.stages
			if row.inspection and cint(row.inspection_every) < 1
		]

	def validate_hooks(self):
		blocks = actions.registry()
		[self.validate_hook(row, blocks) for row in self.stage_hooks]
		entering = [row for row in self.stage_hooks if row.action == actions.ENTER_STOCK]
		if len(entering) > 1:
			frappe.throw(_("Only one stage can put the unit into stock"))
		if entering and self.branch_of(entering[0].operation):
			frappe.throw(_("The unit enters stock on the main line only"))

	def validate_hook(self, row, blocks):
		block = blocks.get(row.action)
		if not block:
			frappe.throw(_("Hook {0} is not registered").format(row.action))
		label = _(block["label"])
		if self.branch_of(row.operation) is None:
			frappe.throw(_("Hook {0}: {1} is not a stage of the route").format(label, row.operation))
		tracks = self.tracks_of(row.operation)
		misplaced = (row.event == actions.BLANK_REJECTED and tracks != actions.BLANK) or (
			tracks == actions.QUANTITY and row.event not in (actions.BEFORE_PASS, actions.AFTER_PASS)
		)
		if misplaced or tracks not in actions.tracks_of(block):
			frappe.throw(_("Hook {0} does not fit stage {1}").format(label, row.operation))
		if row.event == actions.BUTTON and not row.button:
			frappe.throw(_("Hook {0}: choose the button that runs it").format(label))
		if row.event != actions.BUTTON:
			row.button = None
		if row.event not in block["events"]:
			frappe.throw(
				_("Hook {0} does not work on event {1}").format(label, _(row.event, context="Process Route"))
			)
		[
			frappe.throw(message)
			for message in hook_params.problems(label, block["params"], hook_params.values(row))
		]

	def check_complete(self):
		from erpnext.manufacturing.flow.routes import boms_operations

		if not any(not row.branch for row in self.stages):
			frappe.throw(_("The main line has no stages"))
		empty = [
			row.branch_name
			for row in self.branches
			if not any(stage.branch == row.branch_name for stage in self.stages)
		]
		if empty:
			frappe.throw(_("Branches without stages: {0}").format(", ".join(empty)))
		if not any(row.action == actions.ENTER_STOCK for row in self.stage_hooks):
			frappe.throw(_("No stage puts the unit into stock: add the hook to a stage"))
		if not self.boms:
			frappe.throw(_("Add a bill of materials to the route"))
		known = boms_operations([row.bom for row in self.boms])
		extra = [row.operation for row in self.bom_stages() if row.operation not in known]
		if extra:
			frappe.throw(
				_("No bill of materials of the route has these operations: {0}").format(", ".join(extra))
			)

	def validate_boms(self):
		boms = [row.bom for row in self.boms]
		if len(set(boms)) < len(boms):
			frappe.throw(_("A bill of materials is listed twice"))
		if boms and not self.company:
			self.company = frappe.db.get_value("BOM", boms[0], "company")
		[self.validate_bom(bom) for bom in boms]

	def validate_bom(self, bom):
		found = frappe.db.get_value("BOM", bom, ["docstatus", "company"], as_dict=True)
		if found.docstatus != 1:
			frappe.throw(_("BOM {0} must be submitted").format(bom))
		if found.company != self.company:
			frappe.throw(_("BOM {0} belongs to another company").format(bom))
		if self.status != "Active":
			return
		rival = next((name for name in self.active_rivals(bom)), None)
		if rival:
			frappe.throw(_("BOM {0} already runs on route {1}").format(bom, rival))
		self.validate_bom_operations(bom)

	def active_rivals(self, bom):
		parents = frappe.get_all(
			"Process Route BOM",
			filters={"bom": bom, "parenttype": "Process Route", "parent": ("!=", self.name)},
			pluck="parent",
		)
		return frappe.get_all(
			"Process Route", filters={"name": ("in", parents or [""]), "status": "Active"}, pluck="name"
		)

	def validate_bom_operations(self, bom):
		from erpnext.manufacturing.flow.routes import bom_operations

		found = bom_operations(bom)
		absent = sorted(found - {row.operation for row in self.stages})
		if absent:
			frappe.throw(
				_("BOM {0} has operations that are not stages of the route: {1}").format(
					bom, ", ".join(absent)
				)
			)
		if self.stock_operation() not in found:
			frappe.throw(
				_("BOM {0} has no operation {1}, where the unit enters stock").format(
					bom, self.stock_operation()
				)
			)

	def stock_operation(self):
		return next((row.operation for row in self.stage_hooks if row.action == actions.ENTER_STOCK), None)

	def bom_stages(self):
		return [
			row for row in self.stages if self.tracks_of(row.operation) in (actions.UNIT, actions.QUANTITY)
		]

	def validate_buttons(self):
		pairs = [(row.operation, row.button) for row in self.stage_buttons]
		if len(set(pairs)) < len(pairs):
			frappe.throw(_("A button is listed twice on one stage"))
		hooked = {(row.operation, row.button) for row in self.stage_hooks if row.event == actions.BUTTON}
		[self.validate_button(row, hooked) for row in self.stage_buttons]
		lost = [f"{operation}: {button}" for operation, button in sorted(hooked - set(pairs))]
		if lost:
			frappe.throw(
				_("These hooks wait for a button the stage does not have: {0}").format(", ".join(lost))
			)

	def validate_button(self, row, hooked):
		if self.branch_of(row.operation) is None:
			frappe.throw(_("Button {0}: {1} is not a stage of the route").format(row.button, row.operation))
		button = frappe.db.get_value("Flow Button", row.button, ["asks", "outcome"], as_dict=True)
		if (row.operation, row.button) in hooked:
			return
		if button.asks in (buttons.QUANTITY, buttons.PART):
			frappe.throw(
				_("Stage {0}: button {1} asks for an answer no hook uses, add a hook to it").format(
					row.operation, row.button
				)
			)
		if button.outcome != buttons.TO_REPAIR:
			frappe.throw(
				_("Stage {0}: button {1} does nothing, add a hook to it").format(row.operation, row.button)
			)

	def validate_locked_stages(self):
		before = self.get_doc_before_save()
		if not before or before.status == "Draft" or not self.has_live_units():
			return
		if layout_of(before) != layout_of(self):
			frappe.throw(
				_("Route {0} has units in progress: create a new version to change its stages").format(
					self.name
				)
			)

	def has_live_units(self):
		return bool(
			frappe.db.exists("Production Unit", {"route": self.name, "status": ("in", LIVE_UNIT_STATUSES)})
		) or counted.in_use(route=self.name)

	def on_trash(self):
		if frappe.db.exists("Production Unit", {"route": self.name}):
			frappe.throw(_("Route {0} was used by units and can only be archived").format(self.name))


def _value(row, field):
	return (
		json.dumps(hook_params.values(row), sort_keys=True) if field == "params" else row.get(field) or None
	)


def _rows(rows, fields):
	return [tuple(_value(row, field) for field in fields) for row in rows]


def layout_of(doc):
	return (
		_rows(doc.stages, STAGE_FIELDS),
		_rows(doc.branches, BRANCH_FIELDS),
		_rows([row for row in doc.stage_hooks if row.action == actions.ENTER_STOCK], HOOK_FIELDS),
	)
