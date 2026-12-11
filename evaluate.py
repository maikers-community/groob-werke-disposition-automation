"""Evaluate labelled parts without a model or network access; emit measured JSON, including misses."""
import argparse
import json
import math
import statistics
import time
from pathlib import Path

from data_io import parse_catalogue
from engine import ENGINE_VERSION, derive_variant_record

LABELS = {"DUPLICATE_BLOCKED", "VARIANT_MATCHED", "NEW_DESIGN_REQUIRED", "INVALID"}


def evaluate(dataset, catalogue=None):
    cases = dataset.get("cases") if isinstance(dataset, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError("An evaluation dataset needs a nonempty cases list.")
    rows, times, price_errors, parent_hits = [], [], [], []
    tp = fp = fn = labelled_prices = 0
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or case.get("expected") not in LABELS:
            raise ValueError("Each case needs an expected classification from the documented labels.")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise ValueError("Evaluation case IDs must be nonempty and unique.")
        seen.add(case_id)
        price = case.get("actual_price_eur")
        if price is not None:
            if isinstance(price, bool) or not isinstance(price, (float, int)) or not math.isfinite(price) or price <= 0:
                raise ValueError(f"{case_id}: actual_price_eur must be finite and positive.")
            labelled_prices += 1
        started = time.perf_counter()
        try:
            result = derive_variant_record(case.get("part"), catalogue)
            predicted = result["decision"]
        except ValueError as exc:
            result, predicted = {"message": str(exc)}, "INVALID"
        times.append((time.perf_counter() - started) * 1000)
        parent = result.get("parent_material_id", result.get("existing_material_id"))
        row = {"id": case_id, "expected": case["expected"], "predicted": predicted,
               "passed": predicted == case["expected"], "parent": parent}
        if case.get("expected_parent") is not None:
            parent_hits.append(parent == case["expected_parent"])
            row["parent_correct"] = parent_hits[-1]
            row["passed"] = row["passed"] and parent_hits[-1]
        truth, positive = case["expected"] == "DUPLICATE_BLOCKED", predicted == "DUPLICATE_BLOCKED"
        tp += truth and positive
        fp += not truth and positive
        fn += truth and not positive
        if price is not None and predicted == "VARIANT_MATCHED":
            proposed = result["bucket_2_delta_derived"]["estimated_standard_price_eur"]
            price_errors.append(abs(proposed - price))
            row.update(actual_price_eur=price, proposed_price_eur=proposed, absolute_error_eur=price_errors[-1])
        rows.append(row)
    ratio = lambda numerator, denominator: numerator / denominator if denominator else None
    return {"engine_version": ENGINE_VERSION, "dataset_kind": dataset.get("dataset_kind", "unspecified"),
            "dataset_note": dataset.get("note", ""), "cases": len(rows), "passed": sum(row["passed"] for row in rows),
            "classification_accuracy": ratio(sum(row["predicted"] == row["expected"] for row in rows), len(rows)),
            "duplicate_precision": ratio(tp, tp + fp), "duplicate_recall": ratio(tp, tp + fn),
            "duplicate_false_positives": fp, "duplicate_false_negatives": fn,
            "parent_accuracy": ratio(sum(parent_hits), len(parent_hits)), "parent_label_count": len(parent_hits),
            "price_mae_eur": statistics.mean(price_errors) if price_errors else None,
            "price_evaluated_count": len(price_errors), "price_label_count": labelled_prices,
            "mean_latency_ms": statistics.mean(times), "max_latency_ms": max(times), "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--catalogue", type=Path)
    args = parser.parse_args()
    try:
        catalogue = parse_catalogue(args.catalogue.read_bytes(), args.catalogue.name) if args.catalogue else None
        report = evaluate(json.loads(args.dataset.read_text(encoding="utf-8")), catalogue)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if report["passed"] == report["cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
