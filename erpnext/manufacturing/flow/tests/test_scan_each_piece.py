from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import components, requirements

UNIT = frappe._dict(production_line=None, components=[])
STOCK = {"B-1": [("Stores", 1)], "B-2": [("Stores", 30)]}


def row(**values):
	return frappe._dict({"item_code": "BATT", "qty": 2, "each": True, **values})


class TestScanEachPiece(IntegrationTestCase):
	def load(self, codes, **values):
		with (
			patch.object(requirements, "required", return_value=[row(**values)]),
			patch.object(
				components, "resolve", side_effect=lambda c, _u: {"item_code": "BATT", "batch_no": c}
			),
			patch.object(components, "_batch_stock", side_effect=lambda batch, _item: STOCK[batch]),
			patch.object(components, "_excluded", return_value=set()),
			patch.object(components, "_checked", side_effect=lambda component, _unit, _stage: component),
			patch.object(components.frappe.db, "get_value", return_value=0),
		):
			taken = []
			for code in codes:
				taken.append(components.plan(UNIT, 1, code, taken=taken))
			return [(c["batch_no"], c["qty"]) for c in taken]

	def test_one_scan_counts_one_piece(self):
		self.assertEqual(self.load(["B-2"]), [("B-2", 1)])
		self.assertEqual(self.load(["B-2", "B-2"]), [("B-2", 1), ("B-2", 1)])

	def test_pieces_come_from_different_batches(self):
		self.assertEqual(self.load(["B-1", "B-2"]), [("B-1", 1), ("B-2", 1)])

	def test_the_batch_runs_out_with_what_is_already_loaded(self):
		self.assertRaises(frappe.ValidationError, self.load, ["B-1", "B-1"])

	def test_a_scan_over_the_norm_is_refused(self):
		self.assertRaises(frappe.ValidationError, self.load, ["B-2", "B-2", "B-2"])

	def test_without_the_tick_one_scan_counts_everything(self):
		self.assertEqual(self.load(["B-2"], each=False, qty=25), [("B-2", 25)])
