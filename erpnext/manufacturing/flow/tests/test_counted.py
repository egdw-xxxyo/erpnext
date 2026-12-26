from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.manufacturing.flow import counted, routes

STAGES = [
	frappe._dict(idx=1, operation="Body", stage_name="Body", branch=None),
	frappe._dict(idx=2, operation="Close", stage_name="Close", branch=None),
	frappe._dict(idx=3, operation="Case", stage_name="Case", branch="Cases"),
	frappe._dict(idx=4, operation="Print", stage_name="Print", branch="Lids"),
	frappe._dict(idx=5, operation="Sand", stage_name="Sand", branch="Lids"),
]
BRANCHES = [
	frappe._dict(branch_name="Cases", tracks="Quantity", merge_operation="Close", when_short="Stop"),
	frappe._dict(branch_name="Lids", tracks="Quantity", merge_operation="Case", when_short="Stop"),
]


PIECES = {"Print": 2, "Sand": 2}


class TestCounted(IntegrationTestCase):
	def setUp(self):
		self.pieces = dict(PIECES)
		self.enterContext(
			patch.object(routes, "pieces", side_effect=lambda _b, operation: self.pieces.get(operation, 1))
		)
		self.counts = {}
		self.passed = {}
		self.enterContext(
			patch.object(routes, "route_doc", return_value=frappe._dict(stages=STAGES, branches=BRANCHES))
		)
		self.enterContext(
			patch.object(
				routes,
				"path",
				side_effect=lambda _r, branch, _b: [
					s for s in STAGES if (s.branch or None) == (branch or None)
				],
			)
		)
		self.enterContext(
			patch.object(
				counted,
				"_totals",
				side_effect=lambda _o, op, lock=False: frappe._dict(
					zip(("good", "rejected"), self.counts.get(op, (0, 0)), strict=True)
				),
			)
		)
		self.enterContext(
			patch.object(
				counted,
				"_passed_units",
				side_effect=lambda _o, op, status=None, lock=False: 0 if status else self.passed.get(op, 0),
			)
		)

	def ready(self, idx):
		return [row.ready for row in counted.sources("WO", "R", STAGES[idx - 1], "BOM")]

	def test_a_stage_takes_what_the_previous_one_made(self):
		self.counts = {"Print": (20, 3), "Sand": (12, 1)}
		self.assertEqual(self.ready(5), [7])
		self.assertEqual(self.ready(4), [])

	def test_a_nested_branch_is_used_by_the_ratio_and_rejects_use_parts_too(self):
		self.counts = {"Sand": (20, 0), "Case": (6, 1)}
		self.assertEqual(self.ready(3), [6])

	def test_the_main_line_takes_ready_pieces_by_passed_units(self):
		self.counts = {"Case": (6, 0)}
		self.passed = {"Close": 4}
		self.assertEqual(self.ready(2), [2])

	def test_need_follows_the_ratio_and_the_losses_of_the_next_stages(self):
		self.counts = {"Case": (0, 1), "Sand": (0, 3)}
		need = [counted.needed("WO", 10, "R", STAGES[i], "BOM") for i in (2, 4, 3)]
		self.assertEqual(need, [10, 22, 25])

	def test_materials_of_nested_branches_land_with_the_joined_unit(self):
		found = {row.operation for row in routes.carried("R", STAGES[1], "BOM")}
		self.assertEqual(found, {"Case", "Print", "Sand"})
		self.assertEqual(routes.lands_at("R", STAGES[3]).operation, "Close")

	def test_the_ratio_comes_from_the_parts_per_item_of_the_bom(self):
		self.pieces.update({"Case": 2, "Print": 6, "Sand": 6})
		self.assertEqual(counted.per("R", BRANCHES[1], "BOM"), 3)
		self.assertEqual(counted.per("R", BRANCHES[0], "BOM"), 2)
		self.assertEqual(counted.problems("R", "BOM"), [])

	def test_parts_that_do_not_fit_the_route_are_reported(self):
		self.pieces.update({"Sand": 3})
		self.assertEqual(len(counted.problems("R", "BOM")), 1)
		self.pieces = {"Print": 3, "Sand": 3, "Case": 2}
		self.assertEqual(len(counted.problems("R", "BOM")), 1)
		self.pieces = {"Print": 2, "Sand": 2, "Close": 2}
		self.assertEqual(len(counted.problems("R", "BOM")), 1)

	def test_shortage_stops_or_warns_as_the_branch_says(self):
		source = frappe._dict(branch="Lids", per=2, ready=3, stops=True)
		self.assertRaises(frappe.ValidationError, counted._check_sources, [source], 2)
		self.assertEqual(counted._check_sources([source], 1), [])
		self.assertEqual(len(counted._check_sources([frappe._dict(source, stops=False)], 2)), 1)

	def test_only_whole_numbers_are_taken(self):
		self.assertEqual(counted._whole("20", "Done"), 20)
		self.assertRaises(frappe.ValidationError, counted._whole, "1.5", "Done")
		self.assertRaises(frappe.ValidationError, counted._whole, -1, "Done")
