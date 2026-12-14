import ast
import json
import re

import frappe
from frappe import _
from frappe.model.document import Document

KEY = re.compile(r"^[a-z][a-z0-9_]*$")


def _defined(tree):
	return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


class FlowHook(Document):
	def validate(self):
		if not KEY.match(self.hook_key or ""):
			frappe.throw(_("Key: latin letters, digits and underscores, starting with a letter"))
		events = [row.event for row in self.events]
		if len(set(events)) < len(events):
			frappe.throw(_("An event is listed twice"))
		try:
			tree = ast.parse(self.script or "")
		except SyntaxError as error:
			frappe.throw(_("Script error on line {0}: {1}").format(error.lineno, error.msg))
		keys = [row.fieldname for row in self.params]
		if any(not KEY.match(key or "") for key in keys):
			frappe.throw(_("Parameter key: latin letters, digits and underscores, starting with a letter"))
		if len(set(keys)) < len(keys):
			frappe.throw(_("A parameter is listed twice"))
		[self.validate_param(row) for row in self.params]
		if "run" not in _defined(tree):
			frappe.throw(_("The script must define run(e)"))

	def validate_param(self, row):
		if row.fieldtype in ("Link", "Select") and not (row.options or "").strip():
			frappe.throw(_("Parameter {0}: set the options").format(row.label))
		if row.fieldtype == "Link" and not frappe.db.exists("DocType", row.options):
			frappe.throw(_("Parameter {0}: DocType {1} not found").format(row.label, row.options))
		if row.link_filters:
			try:
				json.loads(row.link_filters)
			except ValueError:
				frappe.throw(_("Parameter {0}: filters are not valid JSON").format(row.label))
