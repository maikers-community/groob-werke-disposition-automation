"""Strict CSV/JSON imports for supported CAD descriptors and historical master records."""
import csv
import io
import json
import re
from pathlib import Path
from typing import Any, Dict, List

from engine import PART_KEYS, validate_catalogue, validate_part

MAX_BYTES = 10 * 1024 * 1024
MAX_REQUESTS = 1000
MAX_CATALOGUE_ROWS = 10000
NUMERIC = set(PART_KEYS[:5]) | {"base_price_eur", "annual_demand", "actual_lead_time_days", "demand_cv", "safety_stock"}


def _number(text: Any, semicolons: bool) -> float:
    """Files separated by semicolons come from spreadsheets that also write decimal commas."""
    if semicolons and isinstance(text, str):
        if re.fullmatch(r"\s*-?\d{1,3}(\.\d{3})+(,\d+)?\s*", text):
            raise ValueError("ambiguous thousands separator")  # 1.200 could be 1200 or 1.2
        text = text.replace(",", ".")
    return float(text)


def _rows(content: bytes, filename: str, collection: str, limit: int) -> List[Dict[str, Any]]:
    if len(content) > MAX_BYTES:
        raise ValueError("Import files must be at most 10 MB.")
    try:
        text = content.decode("utf-8-sig")
        suffix = Path(filename).suffix.lower()
        if suffix == ".csv":
            header = text.lstrip().split("\n", 1)[0]
            semicolons = header.count(";") > header.count(",")
            reader = csv.DictReader(io.StringIO(text), delimiter=";" if semicolons else ",")
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError("CSV headers must be present and unique.")
            rows = []
            for row in reader:
                if None in row:
                    raise ValueError(f"Row {len(rows) + 1} has more values than headers. If numbers use decimal commas, "
                                     "separate the columns with semicolons.")
                for key in NUMERIC & row.keys():
                    try:
                        row[key] = _number(row[key], semicolons)
                    except (TypeError, ValueError):
                        raise ValueError(f"Row {len(rows) + 1}: {key} must be a number without thousands separators, "
                                         f"not {str(row[key] or 'empty')[:40]!r}.") from None
                rows.append(row)
                if len(rows) > limit:
                    raise ValueError(f"At most {limit:,} rows can be imported at once.")
        elif suffix == ".json":
            rows = json.loads(text)
            if isinstance(rows, dict):
                rows = rows.get(collection, [rows])
        else:
            raise ValueError("Use a .csv or .json file.")
    except UnicodeDecodeError:
        raise ValueError("The file isn't saved as UTF-8. In Excel, choose the file type CSV UTF-8.") from None
    except RecursionError:
        raise ValueError("The JSON file is nested too deeply.") from None
    except (json.JSONDecodeError, csv.Error) as exc:
        raise ValueError(f"Invalid UTF-8 {Path(filename).suffix} file: {exc}") from exc
    if not isinstance(rows, list) or not 1 <= len(rows) <= limit or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Provide between 1 and {limit:,} objects in the {collection} collection.")
    return rows


def parse_requests(content: bytes, filename: str) -> List[Dict[str, Any]]:
    rows, requests, seen = _rows(content, filename, "requests", MAX_REQUESTS), [], set()
    for index, row in enumerate(rows, 1):
        request_id = row.get("request_id", f"IMPORT-{index:04d}")
        if not isinstance(request_id, str) or not request_id.strip() or request_id in seen:
            raise ValueError(f"Row {index}: request_id must be nonempty and unique within the file.")
        title = row.get("title", "Imported part")
        if not isinstance(title, str):
            raise ValueError(f"Row {index}: title must be text.")
        raw = row.get("part", {key: row.get(key) for key in PART_KEYS})
        try:
            validated = validate_part(raw)
        except ValueError as exc:
            raise ValueError(f"Row {index} ({request_id}): {exc}") from exc
        requests.append({"request_id": request_id, "title": title,
                         "part": {key: validated[key] for key in PART_KEYS}})
        seen.add(request_id)
    return requests


def parse_catalogue(content: bytes, filename: str) -> List[Dict[str, Any]]:
    return validate_catalogue(_rows(content, filename, "catalogue", MAX_CATALOGUE_ROWS))
