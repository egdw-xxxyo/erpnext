from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import actions, blank_post, next_step, printing, scanner

COMPANY = "Printing Test Company"
RIGHT = "Printing Test 58x40"
WRONG = "Printing Test 50x40"
POST = "Printing Test Post"
OWN = "Printing Test Own"
SPARE = "Printing Test Spare"
TEMPLATE = "Printing Test Template"
LABEL = frappe._dict(label_template=TEMPLATE, label_size=RIGHT, label_printer=None)


def put(doctype, name, **values):
	doc = frappe.get_doc({"doctype": doctype, "name": name, **values})
	doc.db_insert(ignore_if_duplicate=True)
	doc.update_children()
	return doc


class TestPrinting(IntegrationTestCase):
	def setUp(self):
		frappe.db.savepoint("printing_test")
		self.addCleanup(frappe.db.rollback, save_point="printing_test")
		for size, width in ((RIGHT, 58), (WRONG, 50)):
			put("Label Size", size, size_name=size, width_mm=width, height_mm=40)
		put(
			"Label Template",
			TEMPLATE,
			template_name=TEMPLATE,
			label_size=RIGHT,
			reference_doctype="Production Unit",
		)
		for name, size in ((OWN, WRONG), (SPARE, RIGHT)):
			put(
				"Label Printer",
				name,
				printer_name=name,
				company=COMPANY,
				is_enabled=1,
				mock_printing=1,
				loaded_label_size=size,
			)
		put(
			"Workplace",
			POST,
			workplace_name=POST,
			company=COMPANY,
			is_active=1,
			printers=[{"label_printer": OWN, "is_default": 1}],
		)
		self.shift = put("Production Shift", "PRINTING-SHIFT", workplace=POST, status="Open").name
		self.row = frappe._dict(name="SCANNER", workplace=POST, employee="PRINTING-EMPLOYEE")

	def switch(self, printer):
		with (
			patch.object(printing, "_of_post", return_value=[LABEL]),
			patch("erpnext.manufacturing.flow.engine.open_shift", return_value=self.shift),
			patch.object(frappe.model.document.Document, "_validate_links"),
		):
			printing._switch(self.row, RIGHT, printer)

	def job(self, name, **values):
		return put(
			"Print Job",
			name,
			workplace=POST,
			label_template=TEMPLATE,
			label_size=RIGHT,
			label_printer=SPARE,
			reference_doctype="Production Unit",
			reference_name=f"UNIT-{name}",
			creation=frappe.utils.now_datetime(),
			**values,
		)

	def test_a_wrong_roll_stops_the_step(self):
		with patch("erpnext.devices.doctype.label_printer.label_printer.queue_print_job") as queued:
			self.assertRaises(frappe.ValidationError, printing.print_for_post, LABEL, "UNIT", POST)
		queued.assert_not_called()

	def test_a_measurement_is_kept_even_if_the_label_cannot_print(self):
		with (
			patch(
				"erpnext.devices.doctype.label_printer.label_printer.queue_print_job",
				return_value={"print_job": "PJ-X"},
			),
			patch.object(printing, "_enqueue"),
			actions._event(actions.MEASURED),
		):
			self.assertIn(WRONG, printing.print_for_post(LABEL, "UNIT", POST))

	def test_the_worker_moves_the_post_to_a_suitable_printer(self):
		self.switch(SPARE)
		place = printing._place(POST, LABEL)
		self.assertEqual((place.own, place.printer), (OWN, SPARE))
		self.assertIsNone(printing._trouble(POST, LABEL, place.printer, printing.FRESH))

	def test_another_roll_is_refused(self):
		put(
			"Label Printer",
			OWN + " 2",
			company=COMPANY,
			is_enabled=1,
			mock_printing=1,
			loaded_label_size=WRONG,
		)
		self.assertRaises(frappe.ValidationError, self.switch, OWN + " 2")

	def test_the_end_of_the_shift_returns_the_own_printer(self):
		self.switch(SPARE)
		printing.end_of_shift(self.shift, frappe.utils.now_datetime())
		self.assertEqual(printing._place(POST, LABEL).printer, OWN)

	def test_only_suitable_printers_are_offered(self):
		found = printing._choices(POST, RIGHT)
		self.assertEqual([row["printer"] for row in found["suitable"]], [SPARE])
		self.assertEqual([row["printer"] for row in found["others"]], [OWN])

	def test_a_dead_printer_is_not_offered(self):
		frappe.db.set_value("Label Printer", SPARE, {"mock_printing": 0, "ip_address": "10.0.0.1"})
		with patch.object(printing, "_probe", return_value=False):
			self.assertEqual(printing._choices(POST, RIGHT)["suitable"], [])

	def test_the_label_of_a_temporary_printer_is_scanned_first(self):
		self.switch(SPARE)
		self.job("PJ-1", status="Printed", printer_substitution=printing._place(POST, LABEL).substitution)
		waiting = printing.unconfirmed(POST)
		self.assertEqual([row.name for row in waiting], ["PJ-1"])

		def scan(name):
			return frappe._dict(scan_type="production_unit", doc=frappe._dict(name=name))

		self.assertRaises(frappe.ValidationError, scanner._confirm_label, scan("OTHER"), waiting)
		self.assertTrue(scanner._confirm_label(scan("UNIT-PJ-1"), waiting))
		self.assertEqual(printing.unconfirmed(POST), [])

	def test_a_label_of_the_own_printer_needs_no_scan(self):
		self.job("PJ-2", status="Printed")
		self.assertEqual(printing.unconfirmed(POST), [])

	def test_a_failed_label_stays_until_it_is_printed(self):
		self.job("PJ-3", status="Failed", error_message="no roll")
		self.assertEqual([row.name for row in printing.failed(POST)], ["PJ-3"])
		frappe.db.set_value("Print Job", "PJ-3", "status", "Printed")
		self.assertEqual(printing.failed(POST), [])

	def test_a_refused_label_leaves_no_unit(self):
		before = frappe.db.count("Production Unit")
		place = frappe._dict(route="R", stage=frappe._dict(stage_name="S"))

		def made(_item):
			return put("Production Unit", "PRINTING-UNIT", status="Free").name

		with (
			patch.object(blank_post, "_place", return_value=place),
			patch.object(blank_post.labels, "new_free_unit", side_effect=made),
			patch.object(blank_post.actions, "run_for", side_effect=frappe.ValidationError),
		):
			self.assertRaises(frappe.ValidationError, blank_post.accept, POST, "ITEM", None)
		self.assertEqual(frappe.db.count("Production Unit"), before)

	def test_post_is_told_to_scan_the_waiting_label(self):
		session = frappe._dict(workplace=POST, state=None, context={})
		waiting = [frappe._dict(reference_name="UNIT-1")]
		with patch.object(printing, "unconfirmed", return_value=waiting):
			self.assertIn("UNIT-1", next_step.of_session(session)["title"])

	def test_failure_reaches_the_post_in_the_language_of_the_user(self):
		self.job("LANG")
		seen = []
		with (
			patch.object(printing, "get_user_lang", return_value="uk"),
			patch.object(frappe.local, "lang", "en"),
			patch.object(
				printing, "_tell_post", side_effect=lambda workplace: seen.append(frappe.local.lang)
			),
			patch(
				"erpnext.devices.doctype.label_printer.label_printer.print_label",
				side_effect=frappe.ValidationError,
			),
			self.assertRaises(frappe.ValidationError),
		):
			printing.send("LANG")
		self.assertEqual(seen, ["uk"])

	def reject_with(self, notes):
		place = frappe._dict(route="R", stage=frappe._dict(operation="Mark"))
		with (
			patch.object(blank_post, "_place", return_value=place),
			patch.object(blank_post, "_warehouse", return_value="W"),
			patch.object(blank_post.stock, "_entry"),
			patch.object(
				blank_post.stock,
				"_submit",
				side_effect=lambda doc: put("Label Size", "BLANK-ENTRY", size_name="BLANK-ENTRY").name,
			),
			patch.object(actions, "run_for", side_effect=notes) as hooks,
		):
			return blank_post.reject(POST, "BLANK", "EMP"), hooks.call_args

	def test_rejected_blank_runs_its_hooks(self):
		(item, entry, notes), call = self.reject_with([["printed"]])
		self.assertEqual((item, entry, notes), ("BLANK", "BLANK-ENTRY", ["printed"]))
		self.assertEqual(call.args[1], actions.BLANK_REJECTED)
		self.assertEqual((call.kwargs["item_code"], call.kwargs["stock_entry"]), ("BLANK", "BLANK-ENTRY"))

	def test_refused_hook_leaves_the_blank_in_stock(self):
		with self.assertRaises(frappe.ValidationError):
			self.reject_with(frappe.ValidationError)
		self.assertFalse(frappe.db.exists("Label Size", "BLANK-ENTRY"))

	def test_label_without_a_number_is_not_awaited(self):
		self.switch(SPARE)
		substitution = frappe.db.get_value("Printer Substitution", {"workplace": POST})
		job = self.job("REJECT", status="Printed", printer_substitution=substitution)
		self.assertTrue(printing.unconfirmed(POST))
		frappe.db.set_value("Print Job", job.name, "reference_doctype", "Stock Entry")
		self.assertFalse(printing.unconfirmed(POST))
