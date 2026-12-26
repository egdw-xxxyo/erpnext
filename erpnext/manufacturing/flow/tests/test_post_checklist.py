from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import checklist, post_checklist

STEPS = [
	frappe._dict(name="s1", step="Clean the table", required=1),
	frappe._dict(name="s2", step="Look at the drawing", required=0),
]
FOUND = frappe._dict(name="LIST", steps=STEPS, instruction=None, instruction_file=None)
POST = frappe._dict(
	route="R",
	operation="Grind",
	stage_name="Grind",
	workplace="W",
	item_code="I",
	subject="WO",
	commands=["C"],
)


class TestPostChecklist(IntegrationTestCase):
	def state(self, ticks, enforced=True):
		self.enterContext(patch.object(post_checklist, "_state", return_value=(FOUND, ticks, None)))
		self.enterContext(patch.object(checklist, "enforced", return_value=enforced))

	def test_a_required_step_blocks_the_command_of_the_post(self):
		self.state({})
		self.assertEqual(post_checklist.view(POST)["blocks_commands"], ["C"])
		self.assertRaises(frappe.ValidationError, post_checklist.check, POST)

	def test_only_required_steps_matter(self):
		self.state({"s1": {}})
		self.assertEqual(post_checklist.view(POST)["blocks_commands"], [])
		self.assertIsNone(post_checklist.check(POST))

	def test_without_the_hook_nothing_is_blocked(self):
		self.state({}, enforced=False)
		self.assertEqual(post_checklist.view(POST)["blocks_commands"], [])

	def test_a_foreign_step_is_refused_and_a_tick_can_be_taken_back(self):
		self.assertRaises(frappe.ValidationError, checklist.stepped, FOUND, {}, "other", 1, None)
		self.assertEqual(checklist.stepped(FOUND, {"s1": {}}, "s1", 0, None), {})

	def test_a_stage_without_a_checklist_shows_nothing(self):
		with patch.object(checklist, "find", return_value=None):
			self.assertIsNone(post_checklist.view(POST))
			self.assertIsNone(post_checklist.check(POST))
