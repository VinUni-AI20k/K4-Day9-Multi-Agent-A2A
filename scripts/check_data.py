"""Validate local Olist tables and the 50 assignment input cases."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import CSV_FILES, EXPECTED_CASE_COUNT, REQUIRED_COLUMNS  # noqa: E402
from src.schemas import InputCase  # noqa: E402


def csv_header(path: Path) -> set[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return set(next(csv.reader(handle)))


def main() -> int:
    data_dir = PROJECT_ROOT / "data"
    input_dir = PROJECT_ROOT / "input"
    csv_paths = sorted(data_dir.glob("*.csv"))
    missing_tables = [
        table for table, filename in CSV_FILES.items() if not (data_dir / filename).is_file()
    ]
    missing_columns: dict[str, list[str]] = {}
    for table, required in REQUIRED_COLUMNS.items():
        path = data_dir / CSV_FILES[table]
        if path.is_file():
            missing = sorted(required - csv_header(path))
            if missing:
                missing_columns[table] = missing

    orders_path = data_dir / CSV_FILES["orders"]
    order_ids: set[str] = set()
    if orders_path.is_file() and "orders" not in missing_columns:
        with orders_path.open("r", encoding="utf-8-sig", newline="") as handle:
            order_ids = {row["order_id"] for row in csv.DictReader(handle)}

    case_paths = sorted(input_dir.glob("EC_*.json"))
    valid_cases: list[InputCase] = []
    invalid_files: list[str] = []
    for path in case_paths:
        try:
            case = InputCase.model_validate_json(path.read_text(encoding="utf-8-sig"))
            if case.case_id != path.stem:
                raise ValueError("case_id does not match filename")
            valid_cases.append(case)
        except (ValidationError, ValueError, json.JSONDecodeError):
            invalid_files.append(path.name)

    counts = Counter(case.case_id for case in valid_cases)
    duplicate_count = sum(count - 1 for count in counts.values() if count > 1)
    missing_claimed_orders = [
        case.case_id
        for case in valid_cases
        if case.customer_request.claimed_order_id not in order_ids
    ]
    passed = not any(
        (
            len(csv_paths) != len(CSV_FILES),
            missing_tables,
            missing_columns,
            len(case_paths) != EXPECTED_CASE_COUNT,
            duplicate_count,
            invalid_files,
            missing_claimed_orders,
        )
    )

    print(f"CSV tables found: {len(csv_paths)}")
    print(f"Input cases found: {len(case_paths)}")
    print(f"Duplicated case IDs: {duplicate_count}")
    print(f"Invalid input files: {len(invalid_files)}")
    print(f"Missing claimed orders: {len(missing_claimed_orders)}")
    if missing_tables:
        print("Missing tables: " + ", ".join(missing_tables))
    if missing_columns:
        print("Missing columns: " + json.dumps(missing_columns, ensure_ascii=False))
    if invalid_files:
        print("Invalid files: " + ", ".join(invalid_files))
    if missing_claimed_orders:
        print("Cases with missing orders: " + ", ".join(missing_claimed_orders))
    print(f"Data validation: {'PASSED' if passed else 'FAILED'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

