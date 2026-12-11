import json
import subprocess
import sys
import unittest
from pathlib import Path

from agent_cli import EXAMPLES
from data_io import MAX_BYTES, parse_catalogue, parse_requests
from engine import CATALOGUE
from evaluate import evaluate

ROOT = Path(__file__).resolve().parents[1]


class Imports(unittest.TestCase):
    HEADER = "length_mm;width_mm;height_mm;bore_diameter_mm;bore_depth_mm;material_grade;tolerance_class\n"

    def test_semicolons_and_decimal_commas(self):
        rows = parse_requests((self.HEADER + "120,5;80;15;14,25;15;AL6061;IT7\n").encode("utf-8-sig"), "excel.csv")
        self.assertEqual((rows[0]["part"]["length_mm"], rows[0]["part"]["bore_diameter_mm"]), (120.5, 14.25))

    def test_unclear_numbers_and_encodings_are_explained(self):
        for value in ("1.200", "1.200,5", "12,5,1", "abc", ""):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Row 1: length_mm must be a number"):
                parse_requests((self.HEADER + f"{value};80;15;14;15;AL6061;IT7").encode(), "excel.csv")
        with self.assertRaisesRegex(ValueError, "CSV UTF-8"):
            parse_requests("title\nGehäuse".encode("cp1252"), "excel.csv")
        with self.assertRaisesRegex(ValueError, "semicolons"):
            parse_requests((self.HEADER.replace(";", ",") + "120,5,80,15,14,15,AL6061,IT7").encode(), "parts.csv")

    def test_malformed_json_is_refused_with_a_message(self):
        with self.assertRaisesRegex(ValueError, "nested too deeply"):
            parse_requests(b"[" * 200000, "deep.json")
        for field in ("material_grade", "tolerance_class"):
            for value in (["IT7"], {}, None, 7):
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "must be text"):
                    parse_requests(json.dumps([{**EXAMPLES["variant"], field: value}]).encode(), "parts.json")

    def test_csv_and_nested_json_preserve_the_same_part(self):
        imported = parse_requests((ROOT / "examples/requests.csv").read_bytes(), "requests.csv")
        self.assertEqual(len(imported), 4)
        self.assertEqual(imported[1]["part"], EXAMPLES["variant"])
        self.assertEqual(parse_requests(json.dumps({"requests": imported}).encode(), "parts.json"), imported)

    def test_invalid_imports_fail_before_processing_any_rows(self):
        for content, name in ((b"[]", "parts.json"), (b"broken", "parts.json"),
                              (b"a,a\n1,2", "parts.csv"), (b"{}", "parts.txt"),
                              (b"x" * (MAX_BYTES + 1), "parts.json")):
            with self.assertRaises(ValueError):
                parse_requests(content, name)
        repeated = [{"request_id": "same", "part": EXAMPLES["variant"]}] * 2
        with self.assertRaisesRegex(ValueError, "unique"):
            parse_requests(json.dumps(repeated).encode(), "parts.json")
        with self.assertRaisesRegex(ValueError, "deeper"):
            parse_requests(json.dumps({**EXAMPLES["variant"], "bore_depth_mm": 1000}).encode(), "part.json")

    def test_catalogue_import_validates_history_and_identifiers(self):
        self.assertEqual(parse_catalogue(json.dumps(CATALOGUE).encode(), "catalogue.json"), CATALOGUE)
        with self.assertRaisesRegex(ValueError, "Duplicate material_id"):
            parse_catalogue(json.dumps([CATALOGUE[0]] * 2).encode(), "catalogue.json")

    def test_import_cli_outputs_machine_readable_results(self):
        result = subprocess.run([sys.executable, "agent_cli.py", "--file", "examples/requests.csv", "--json", "--offline"],
                                cwd=ROOT, text=True, capture_output=True, check=True)
        report = json.loads(result.stdout)
        self.assertEqual(report["total"], 4)
        self.assertEqual(report["counts"]["NOT_PROCESSED"], 0)


class Evaluation(unittest.TestCase):
    def test_public_fixtures_pass_without_claiming_price_accuracy(self):
        report = evaluate(json.loads((ROOT / "examples/evaluation.synthetic.json").read_text()))
        self.assertEqual(report["passed"], report["cases"])
        self.assertEqual(report["dataset_kind"], "synthetic_regression")
        self.assertIsNone(report["price_mae_eur"])
        self.assertEqual(report["price_label_count"], 0)

    def test_wrong_labels_and_missing_predictions_are_counted(self):
        report = evaluate({"cases": [
            {"id": "false-positive", "part": EXAMPLES["duplicate"], "expected": "VARIANT_MATCHED",
             "expected_parent": "wrong", "actual_price_eur": 10},
            {"id": "false-negative", "part": EXAMPLES["new"], "expected": "DUPLICATE_BLOCKED"},
        ]})
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["duplicate_false_positives"], 1)
        self.assertEqual(report["duplicate_false_negatives"], 1)
        self.assertEqual(report["parent_accuracy"], 0)
        self.assertEqual(report["price_label_count"], 1)
        self.assertEqual(report["price_evaluated_count"], 0)

    def test_price_metric_uses_supplied_ground_truth(self):
        report = evaluate({"cases": [{"id": "price", "part": EXAMPLES["variant"], "expected": "VARIANT_MATCHED",
                                      "actual_price_eur": 30.99}]})
        self.assertAlmostEqual(report["price_mae_eur"], 1.0)
