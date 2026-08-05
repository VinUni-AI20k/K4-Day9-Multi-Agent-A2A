"""Validate the reproducibility and hard-gate requirements of the submission."""

import argparse
import json
import math
import zipfile
from collections import defaultdict
from pathlib import Path

from agents.coordinator_agent import CoordinatorAgent
from config import (
    FRAMEWORK,
    MODEL_NAME,
    MODEL_PARAMETER_SIZE,
    OFFICIAL_CASE_ORDER_IDS,
    OFFICIAL_INPUT_SOURCE,
    OFFICIAL_README_BLOB_SHA,
    POLICY_VERSION,
)
from data_loader import DataLoader
from main import BASE_DIR, CASE_IDS, INPUT_DIR, METADATA_FILE, OUTPUT_DIR, TRACE_FILE


EXPECTED_FILENAMES = tuple("{}.json".format(case_id) for case_id in CASE_IDS)
EXPECTED_AGENTS = {
    "coordinator",
    "customer_agent",
    "order_product_agent",
    "payment_agent",
    "delivery_agent",
    "policy_agent",
    "verifier_agent",
}
EXPECTED_SECTION_KEYS = {
    "case_assessment": {
        "primary_issue", "secondary_issues", "case_status", "confidence"
    },
    "affected_entities": {
        "order_ids", "item_ids", "seller_ids", "payment_ids"
    },
    "customer_context": {"customer_unique_id", "related_order_ids"},
    "product_context": {"product_ids", "category_names"},
    "delivery_analysis": {
        "delivered_at",
        "estimated_delivery_at",
        "carrier_handoff_at",
        "delivery_variance_hours",
        "seller_handoff_analysis",
        "late_handoff_seller_ids",
    },
    "payment_reconciliation": {
        "currency",
        "item_total_brl",
        "freight_total_brl",
        "expected_total_brl",
        "payment_total_brl",
        "difference_brl",
        "reconciled",
        "payment_types",
    },
    "root_cause_analysis": {"ranked_causes", "responsible_parties"},
    "financial_resolution": {"currency", "recommended_refund_brl"},
}


class SubmissionValidationError(Exception):
    pass


def _load_json(path):
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, ValueError) as exc:
        raise SubmissionValidationError("cannot parse {}: {}".format(path, exc))
    _reject_non_finite(value, str(path))
    return value


def _reject_non_finite(value, location):
    if isinstance(value, float) and not math.isfinite(value):
        raise SubmissionValidationError("non-finite number in {}".format(location))
    if isinstance(value, dict):
        for child in value.values():
            _reject_non_finite(child, location)
    elif isinstance(value, list):
        for child in value:
            _reject_non_finite(child, location)


def _validate_file_sets():
    expected = set(EXPECTED_FILENAMES)
    input_names = {path.name for path in INPUT_DIR.glob("*.json")}
    output_names = {path.name for path in OUTPUT_DIR.glob("*.json")}
    if input_names != expected:
        raise SubmissionValidationError("input JSON set is not exactly EC_001..EC_050")
    if output_names != expected:
        raise SubmissionValidationError("output JSON set is not exactly EC_001..EC_050")


def _validate_outputs_reproducible(data_loader):
    coordinator = CoordinatorAgent(data_loader)
    issue_counts = defaultdict(int)

    for case_id in CASE_IDS:
        input_payload = _load_json(INPUT_DIR / "{}.json".format(case_id))
        saved_output = _load_json(OUTPUT_DIR / "{}.json".format(case_id))
        if input_payload.get("case_id") != case_id:
            raise SubmissionValidationError("{} input case_id mismatch".format(case_id))
        if input_payload.get("policy_version") != POLICY_VERSION:
            raise SubmissionValidationError("{} policy version mismatch".format(case_id))
        if saved_output.get("case_id") != case_id:
            raise SubmissionValidationError("{} output case_id mismatch".format(case_id))

        for section, expected_keys in EXPECTED_SECTION_KEYS.items():
            if set(saved_output.get(section, {})) != expected_keys:
                raise SubmissionValidationError(
                    "{} {} schema mismatch".format(case_id, section)
                )

        order_id = input_payload["customer_request"]["claimed_order_id"]
        if order_id != OFFICIAL_CASE_ORDER_IDS[case_id]:
            raise SubmissionValidationError(
                "{} is not the official checkpoint input".format(case_id)
            )
        coordinator.clear_all_traces()
        reproduced = coordinator.process({
            "case_id": case_id,
            "claimed_order_id": order_id,
        })
        if saved_output != reproduced:
            raise SubmissionValidationError(
                "{} output is stale or not reproducible".format(case_id)
            )
        issue_counts[saved_output["case_assessment"]["primary_issue"]] += 1
    return dict(issue_counts)


def _validate_trace():
    if not TRACE_FILE.is_file():
        raise SubmissionValidationError("logging/trace.jsonl is missing")

    by_case = defaultdict(list)
    previous_case_number = 0
    previous_sequence = 0
    with TRACE_FILE.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                raise SubmissionValidationError(
                    "blank trace line at {}".format(line_number)
                )
            try:
                entry = json.loads(line)
            except ValueError as exc:
                raise SubmissionValidationError(
                    "invalid trace JSON at line {}: {}".format(line_number, exc)
                )
            case_id = entry.get("case_id")
            if case_id not in CASE_IDS:
                raise SubmissionValidationError(
                    "unknown trace case at line {}".format(line_number)
                )
            case_number = int(case_id.split("_")[1])
            if case_number < previous_case_number:
                raise SubmissionValidationError("trace cases are out of order")
            previous_case_number = case_number
            if entry.get("agent") not in EXPECTED_AGENTS:
                raise SubmissionValidationError("unknown agent in trace")
            sequence = entry.get("sequence")
            if not isinstance(sequence, int) or sequence <= previous_sequence:
                raise SubmissionValidationError(
                    "trace sequence must be strictly increasing"
                )
            previous_sequence = sequence
            if not isinstance(entry.get("timestamp"), str) or not entry["timestamp"].endswith("Z"):
                raise SubmissionValidationError("trace timestamps must be UTC")
            by_case[case_id].append(entry)

    if set(by_case) != set(CASE_IDS):
        raise SubmissionValidationError("trace does not cover all 50 cases")

    required_handoffs = {
        "handoff_to_customer_agent",
        "handoff_to_order_product_agent",
        "handoff_to_payment_agent",
        "handoff_to_delivery_agent",
        "handoff_to_policy_agent",
        "handoff_to_verifier_agent",
    }
    for case_id, entries in by_case.items():
        agents = {entry["agent"] for entry in entries}
        actions = {entry.get("action") for entry in entries}
        if agents != EXPECTED_AGENTS:
            raise SubmissionValidationError(
                "{} trace does not include all seven agents".format(case_id)
            )
        if not required_handoffs.issubset(actions):
            raise SubmissionValidationError(
                "{} trace is missing a coordinator handoff".format(case_id)
            )
        verifier_done = [
            entry for entry in entries
            if entry.get("agent") == "verifier_agent"
            and entry.get("action") == "verification_complete"
        ]
        if len(verifier_done) != 1 or verifier_done[0].get("details", {}).get("valid") is not True:
            raise SubmissionValidationError(
                "{} has no successful verifier trace".format(case_id)
            )
    return sum(len(entries) for entries in by_case.values())


def _validate_metadata(trace_count):
    metadata = _load_json(METADATA_FILE)
    expected = {
        "model": MODEL_NAME,
        "parameter_size": MODEL_PARAMETER_SIZE,
        "framework": FRAMEWORK,
        "policy_version": POLICY_VERSION,
        "input_source": OFFICIAL_INPUT_SOURCE,
        "assignment_readme_blob_sha": OFFICIAL_README_BLOB_SHA,
        "processed_cases": 50,
        "trace_entries": trace_count,
    }
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise SubmissionValidationError(
                "metadata.{} must equal {!r}".format(key, value)
            )
    if not str(metadata.get("runtime", "")).startswith("Python "):
        raise SubmissionValidationError("metadata.runtime must declare Python")


def _validate_documents():
    architecture = BASE_DIR / "architecture.md"
    report = BASE_DIR / "individual_02040_PhamNguyenKhanhMinh.md"
    if architecture.stat().st_size < 1000:
        raise SubmissionValidationError("architecture.md is incomplete")
    if not report.is_file() or report.stat().st_size < 1000:
        raise SubmissionValidationError("individual report is missing or incomplete")
    text = report.read_text(encoding="utf-8")
    if "[Họ và tên]" in text or "Crossref" in text:
        raise SubmissionValidationError("individual report still contains template text")


def _validate_zip(zip_path):
    if not zip_path.is_file():
        raise SubmissionValidationError("{} is missing".format(zip_path.name))
    with zipfile.ZipFile(str(zip_path), "r") as archive:
        names = archive.namelist()
        expected_zip_paths = ["output/{}".format(f) for f in EXPECTED_FILENAMES]
        if names != expected_zip_paths:
            raise SubmissionValidationError(
                "ZIP must contain exactly output/EC_001.json..output/EC_050.json"
            )
        for name in names:
            json.loads(archive.read(name).decode("utf-8"))


def validate_submission(require_zip=False):
    _validate_file_sets()
    data_loader = DataLoader(data_dir=str(BASE_DIR / "data"))
    data_loader.load_all()
    issue_counts = _validate_outputs_reproducible(data_loader)
    trace_count = _validate_trace()
    _validate_metadata(trace_count)
    _validate_documents()
    if require_zip:
        _validate_zip(BASE_DIR / "output.zip")
    return {"cases": 50, "trace_entries": trace_count, "issues": issue_counts}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--require-zip", action="store_true", help="also validate output.zip"
    )
    args = parser.parse_args()
    result = validate_submission(require_zip=args.require_zip)
    print("VALID: {} cases, {} trace entries".format(
        result["cases"], result["trace_entries"]
    ))
    for issue, count in sorted(result["issues"].items()):
        print("  {}: {}".format(issue, count))


if __name__ == "__main__":
    main()
