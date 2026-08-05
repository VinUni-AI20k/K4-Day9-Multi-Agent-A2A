"""Run all 50 dispute cases through the multi-agent investigation pipeline."""

import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

from agents.coordinator_agent import CoordinatorAgent
from config import (
    FRAMEWORK,
    MODEL_NAME,
    MODEL_PARAMETER_SIZE,
    MODEL_PROVIDER,
    OFFICIAL_CASE_ORDER_IDS,
    OFFICIAL_INPUT_SOURCE,
    OFFICIAL_README_BLOB_SHA,
    POLICY_VERSION,
)
from data_loader import DataLoader


BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
LOGGING_DIR = BASE_DIR / "logging"
TRACE_FILE = LOGGING_DIR / "trace.jsonl"
METADATA_FILE = LOGGING_DIR / "metadata.json"
CASE_IDS = tuple("EC_{:03d}".format(index) for index in range(1, 51))


def _load_and_validate_inputs():
    """Fail early unless the fixed EC_001..EC_050 input contract is intact."""
    expected_names = {"{}.json".format(case_id) for case_id in CASE_IDS}
    actual_names = {path.name for path in INPUT_DIR.glob("*.json")}
    if actual_names != expected_names:
        missing = sorted(expected_names - actual_names)
        unexpected = sorted(actual_names - expected_names)
        raise ValueError(
            "input/ must contain exactly EC_001.json..EC_050.json; "
            "missing={}, unexpected={}".format(missing, unexpected)
        )

    inputs = []
    for case_id in CASE_IDS:
        path = INPUT_DIR / "{}.json".format(case_id)
        with path.open("r", encoding="utf-8") as stream:
            payload = json.load(stream)

        if payload.get("case_id") != case_id:
            raise ValueError("{} has a mismatched case_id".format(path.name))
        if payload.get("policy_version") != POLICY_VERSION:
            raise ValueError("{} must use {}".format(path.name, POLICY_VERSION))

        request = payload.get("customer_request", {})
        order_id = request.get("claimed_order_id")
        if not isinstance(order_id, str) or not order_id:
            raise ValueError("{} has no claimed_order_id".format(path.name))
        if order_id != OFFICIAL_CASE_ORDER_IDS[case_id]:
            raise ValueError(
                "{} does not match the official checkpoint input".format(
                    path.name
                )
            )

        scope = payload.get("investigation_scope", {})
        if scope.get("include_customer_history") is not True:
            raise ValueError("{} must include customer history".format(path.name))
        if scope.get("include_product_context") is not True:
            raise ValueError("{} must include product context".format(path.name))
        inputs.append(payload)
    return inputs


def _write_json(path, payload):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def _write_run_artifacts(all_traces, elapsed_seconds):
    """Overwrite trace and metadata so they describe only the latest run."""
    with TRACE_FILE.open("w", encoding="utf-8", newline="\n") as stream:
        for entry in all_traces:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")

    metadata = {
        "model": MODEL_NAME,
        "parameter_size": MODEL_PARAMETER_SIZE,
        "provider": MODEL_PROVIDER,
        "framework": FRAMEWORK,
        "runtime": "Python {}".format(platform.python_version()),
        "policy_version": POLICY_VERSION,
        "input_source": OFFICIAL_INPUT_SOURCE,
        "assignment_readme_blob_sha": OFFICIAL_README_BLOB_SHA,
        "processed_cases": len(CASE_IDS),
        "trace_entries": len(all_traces),
        "elapsed_seconds": round(elapsed_seconds, 2),
        "last_run_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z"),
    }
    _write_json(METADATA_FILE, metadata)


def main():
    started_at = time.time()
    print("=" * 68)
    print("Multi-Agent E-commerce Dispute Resolution - {}".format(POLICY_VERSION))
    print("=" * 68)

    inputs = _load_and_validate_inputs()
    print("[1/3] Loading Olist CSV data...")
    data_loader = DataLoader(data_dir=str(BASE_DIR / "data"))
    data_loader.load_all()

    # Validate every claimed order before writing any output.
    unknown_orders = [
        payload["customer_request"]["claimed_order_id"]
        for payload in inputs
        if not data_loader.get_order(
            payload["customer_request"]["claimed_order_id"]
        )
    ]
    if unknown_orders:
        raise ValueError("claimed orders not found in CSV: {}".format(unknown_orders))

    OUTPUT_DIR.mkdir(exist_ok=True)
    LOGGING_DIR.mkdir(exist_ok=True)
    coordinator = CoordinatorAgent(data_loader)
    all_traces = []
    issue_counts = {}

    print("[2/3] Processing 50 cases...")
    for index, payload in enumerate(inputs, 1):
        case_id = payload["case_id"]
        order_id = payload["customer_request"]["claimed_order_id"]
        coordinator.clear_all_traces()

        output = coordinator.process({
            "case_id": case_id,
            "claimed_order_id": order_id,
        })
        _write_json(OUTPUT_DIR / "{}.json".format(case_id), output)
        all_traces.extend(coordinator.collect_all_traces())

        primary_issue = output["case_assessment"]["primary_issue"]
        issue_counts[primary_issue] = issue_counts.get(primary_issue, 0) + 1
        print(
            "  [{:02d}/50] {} -> {} | refund={} BRL".format(
                index,
                case_id,
                primary_issue,
                output["financial_resolution"]["recommended_refund_brl"],
            )
        )

    elapsed = time.time() - started_at
    print("[3/3] Writing latest-run trace and metadata...")
    _write_run_artifacts(all_traces, elapsed)

    print("Completed 50 cases in {:.2f}s".format(elapsed))
    print("Trace entries: {}".format(len(all_traces)))
    for issue, count in sorted(issue_counts.items()):
        print("  {}: {}".format(issue, count))


if __name__ == "__main__":
    main()
