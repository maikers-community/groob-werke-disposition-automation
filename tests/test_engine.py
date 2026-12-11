import copy
import math
import unittest

from agent import DispositionAgent, WAITING
from agent_cli import EXAMPLES
from engine import CATALOGUE, derive_variant_record, find_parent, validate_catalogue, validate_part


class Geometry(unittest.TestCase):
    def test_impossible_depth_rejected_at_every_backend_entry(self):
        part = {**EXAMPLES["variant"], "bore_depth_mm": 1000.0}
        for operation in (validate_part, find_parent, derive_variant_record, DispositionAgent().run):
            with self.subTest(operation=operation), self.assertRaisesRegex(ValueError, "deeper"):
                operation(part)

    def test_invalid_shapes_and_numeric_values(self):
        for update in ({"height_mm": 0}, {"length_mm": 5001}, {"bore_diameter_mm": 80},
                       {"bore_depth_mm": 0}, {"length_mm": True}, {"width_mm": float("nan")},
                       {"height_mm": float("inf")}, {"material_grade": "unknown"}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_part({**EXAMPLES["variant"], **update})
        for part in (None, [], "part"):
            with self.assertRaises(ValueError):
                validate_part(part)

    def test_no_bore_is_normalized_without_mutating_input(self):
        part = {**EXAMPLES["variant"], "bore_diameter_mm": 0}
        validated = validate_part(part)
        self.assertEqual(validated["bore_depth_mm"], 0)
        self.assertEqual(part["bore_depth_mm"], 15)

    def test_exact_rotated_match_and_near_match_have_different_paths(self):
        exact = EXAMPLES["duplicate"]
        self.assertEqual(find_parent(exact)[0], "DUPLICATE_BLOCKED")
        self.assertEqual(find_parent({**exact, "length_mm": 80, "width_mm": 120})[0], "DUPLICATE_BLOCKED")
        near = {**exact, "length_mm": 120.1}
        self.assertEqual(find_parent(near)[0], "VARIANT_MATCHED")
        run = DispositionAgent().run(near)
        self.assertEqual(run.outcome, WAITING)
        self.assertIn("duplicate_review", run.proposal["open_questions"])


class Planning(unittest.TestCase):
    def test_stock_uses_exported_historical_lead_time(self):
        parent = {**CATALOGUE[0], "actual_lead_time_days": 84, "annual_demand": 1200, "demand_cv": 0.5}
        part = {**EXAMPLES["duplicate"], "bore_diameter_mm": 14}
        result = derive_variant_record(part, [parent])
        values = result["bucket_2_delta_derived"]
        self.assertEqual(values["planned_delivery_time_days"], 84)
        # 100 units/month, CV 0.5, four lead-time months => 165 units stock.
        self.assertEqual(values["safety_stock"], 165)
        self.assertEqual(values["reorder_point"], 569)

    def test_sap_number_is_pending_not_a_reused_placeholder(self):
        for name in ("variant", "swap"):
            result = derive_variant_record(EXAMPLES[name])
            self.assertIsNone(result["sap_bapi_payload"]["BAPI_MATERIAL_SAVEDATA"]["HEADDATA"]["MATERIAL"])

    def test_invalid_demand_is_rejected(self):
        for value in (True, 0, -1, float("nan"), float("inf"), 1e12):
            with self.subTest(value=value), self.assertRaises(ValueError):
                derive_variant_record(EXAMPLES["variant"], annual_demand=value)


class Catalogue(unittest.TestCase):
    def test_empty_catalogue_does_not_silently_use_demo_data(self):
        for operation in (lambda: find_parent(EXAMPLES["variant"], []),
                          lambda: DispositionAgent(catalogue=[]), lambda: validate_catalogue([])):
            with self.assertRaises(ValueError):
                operation()

    def test_duplicate_ids_and_invalid_history_are_rejected(self):
        for catalogue in ([CATALOGUE[0], CATALOGUE[0]], [{**CATALOGUE[0], "base_price_eur": -1}],
                          [{**CATALOGUE[0], "demand_cv": math.inf}], [{**CATALOGUE[0], "procurement_type": "bad"}]):
            with self.assertRaises(ValueError):
                validate_catalogue(catalogue)
        before = copy.deepcopy(CATALOGUE)
        self.assertEqual(validate_catalogue(CATALOGUE), before)
        self.assertEqual(CATALOGUE, before)
