import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import actions, buttons


class TestFlowButton(IntegrationTestCase):
	def make(self, name, **values):
		return frappe.get_doc(
			{"doctype": "Flow Button", "button_name": name, "enabled": 1, "style": "Ordinary", **values}
		).insert()

	def route(self, button, *hooks):
		return frappe.get_doc(
			{
				"doctype": "Process Route",
				"stages": [{"operation": "_Test Winding", "stage_name": "Winding"}],
				"stage_buttons": [{"operation": "_Test Winding", "button": button}],
				"stage_hooks": [
					{
						"operation": "_Test Winding",
						"event": actions.BUTTON,
						"button": name,
						"action": "return_rest",
					}
					for name in hooks
				],
			}
		)

	def test_command_is_created_and_removed_with_the_button(self):
		button = self.make("_Test Call Master", outcome=buttons.TO_REPAIR)
		self.assertTrue(button.command.startswith("CMD-BTN-"))
		self.assertTrue(frappe.db.exists("Scanner Command", {"barcode_id": button.command}))
		self.assertEqual(buttons.by_command(button.command).name, button.name)
		button.delete()
		self.assertFalse(frappe.db.exists("Scanner Command", {"barcode_id": button.command}))

	def test_button_that_does_nothing_is_refused(self):
		self.make("_Test Idle", outcome="Stays on the Stage")
		self.assertRaises(frappe.ValidationError, self.route("_Test Idle").validate_buttons)
		self.route("_Test Idle", "_Test Idle").validate_buttons()

	def test_answer_needs_a_hook_even_when_the_unit_goes_to_repair(self):
		self.make("_Test Break", asks=buttons.QUANTITY, outcome=buttons.TO_REPAIR)
		self.assertRaises(frappe.ValidationError, self.route("_Test Break").validate_buttons)

	def test_hook_of_a_missing_button_is_refused(self):
		self.make("_Test Repair", outcome=buttons.TO_REPAIR)
		self.route("_Test Repair").validate_buttons()
		self.assertRaises(
			frappe.ValidationError, self.route("_Test Repair", "_Test Repair", "_Test Lost").validate_buttons
		)

	def test_missing_answer_is_refused(self):
		button = self.make("_Test Reason", asks=buttons.REASON, outcome=buttons.TO_REPAIR)
		self.assertRaises(frappe.ValidationError, buttons.check_answers, button, buttons.answered({}))
		buttons.check_answers(button, buttons.answered({"repair_comment": "scratch"}))
