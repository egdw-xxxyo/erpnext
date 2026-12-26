from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import engine, next_step, stage_steps

SESSION = frappe._dict(state=None, workplace="WINDING", context={})
PLAN = [{"text": "Scan a unit", "done": 0}, {"text": "Scan the machine", "done": 0}]


class TestNextStep(IntegrationTestCase):
	def waiting(self, running):
		with (
			patch.object(engine, "on_machines", return_value=running),
			patch.object(stage_steps, "of_new_unit", return_value=PLAN),
		):
			return next_step.of_session(SESSION)

	def test_a_free_post_lists_the_steps_of_the_next_unit(self):
		self.assertEqual(self.waiting([])["steps"], PLAN)

	def test_units_on_machines_come_before_the_next_one(self):
		found = self.waiting(
			[frappe._dict(unit="PU-1", workstation="WS-1"), frappe._dict(unit="PU-2", workstation="WS-2")]
		)
		self.assertEqual(found["steps"], [])
		self.assertEqual(len(found["todo"]), 3)
		self.assertIn("PU-1", found["todo"][0])
		self.assertIn("WS-2", found["todo"][1])

	def test_the_query_runs(self):
		self.assertEqual(engine.on_machines("no such workplace"), [])
