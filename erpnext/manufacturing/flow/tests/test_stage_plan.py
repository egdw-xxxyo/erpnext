from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import checklist, requirements, routes, stage_plan


def stage(idx, **fields):
	return frappe._dict(idx=idx, operation=f"OP{idx}", stage_name=f"Stage {idx}", **fields)


class TestStagePlan(IntegrationTestCase):
	def setUp(self):
		self.stages = [stage(1, branch="Lids"), stage(2, branch="Lids")]
		for module, name, value in (
			(routes, "path", self.stages),
			(routes, "counted_joining", []),
			(routes, "joining", []),
			(requirements, "bom_items", ()),
			(requirements, "layout", []),
			(checklist, "find", None),
		):
			self.enterContext(patch.object(module, name, return_value=value))

	def plan(self, found, tracks, operations=()):
		branch = frappe._dict(branch_name="Lids", tracks=tracks, merge_operation="M") if tracks else None
		return stage_plan._of_stage("R", "BOM", found, branch, operations)

	def test_a_counting_stage_takes_parts_from_the_previous_one(self):
		self.assertEqual(len(self.plan(self.stages[0], "Quantity")["steps"]), 1)
		self.assertEqual(len(self.plan(self.stages[1], "Quantity")["steps"]), 2)

	def test_a_batch_stage_without_a_measurement_says_it_does_nothing(self):
		found = self.plan(stage(3), "Batch")
		self.assertEqual(found["steps"], [])
		self.assertTrue(found["note"])

	def test_a_stage_outside_the_bom_is_marked_as_skipped(self):
		found = self.plan(stage(4), None, {"OTHER"})
		self.assertEqual(found["steps"], [])
		self.assertTrue(found["note"])

	def test_the_machine_and_the_measurement_are_steps_of_a_unit_stage(self):
		found = stage(5, needs_workstation=1, inspection="Device")
		self.assertEqual(len(self.plan(found, None)["steps"]), 5)
