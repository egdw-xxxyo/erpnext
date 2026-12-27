import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import stage_steps


def material(**values):
	return {
		"item_code": "FIBER",
		"item_name": "Fiber",
		"uom": None,
		"required": 1,
		"installed": 0,
		"has_serial_no": 0,
		"has_batch_no": 0,
		**values,
	}


def stage(**values):
	return frappe._dict({"needs_workstation": 0, "inspection": "", "auto_pass": 0, **values})


class TestStageSteps(IntegrationTestCase):
	def test_materials_keep_the_order_and_are_done_when_installed(self):
		steps = stage_steps._materials(
			[
				material(item_code="B", has_batch_no=1, required=25, installed=25),
				material(item_code="A", has_serial_no=1),
			]
		)
		self.assertEqual([step["done"] for step in steps], [1, 0])
		self.assertIn("(B) · 25/25", steps[0]["text"])
		self.assertTrue(steps[1]["text"].endswith("(A)"))

	def test_each_piece_is_asked_for_by_name(self):
		each, whole = stage_steps._materials(
			[
				material(has_batch_no=1, each=True, required=2, installed=1),
				material(has_batch_no=1, each=False, required=2),
			]
		)
		self.assertNotEqual(each["text"].split(":")[0], whole["text"].split(":")[0])
		self.assertTrue(each["text"].endswith("1/2"))
		self.assertEqual(each["done"], 0)

	def test_machine_steps_only_when_the_stage_needs_one(self):
		self.assertEqual(stage_steps.machine(stage(), False, False), [])
		self.assertEqual(len(stage_steps.machine(stage(needs_workstation=1), False, False)), 2)
		self.assertEqual(len(stage_steps.machine(stage(needs_workstation=1), False, True)), 1)

	def test_measurement_only_when_the_unit_is_picked(self):
		device = stage(inspection="Device")
		self.assertEqual(stage_steps.measurement(frappe._dict(inspection_required=0), device), [])
		self.assertEqual(
			[step["done"] for step in stage_steps.measurement(frappe._dict(inspection_required=1), device)],
			[0],
		)

	def test_no_button_step_when_the_measurement_closes_the_stage(self):
		row = frappe._dict(inspection_required=1)
		self.assertEqual(stage_steps.finish(row, stage(inspection="Device", auto_pass=1)), [])
		self.assertEqual(len(stage_steps.finish(row, stage(inspection="Device"))), 1)
		self.assertEqual(len(stage_steps.finish(row, stage(inspection="Manual", auto_pass=1))), 1)
