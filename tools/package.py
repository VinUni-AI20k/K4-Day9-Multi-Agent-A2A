import importlib.metadata
import json
import platform
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import (
    BASE_DIR,
    LLM_MAX_TOKENS,
    LLM_MODEL,
    LLM_PARAM_SIZE_B,
    LLM_PROVIDER,
    LLM_SEED,
    LLM_TEMPERATURE,
    LOG_DIR,
    OUTPUT_DIR,
)
from src.contracts import CaseOutput, POLICY_VERSION, TraceRecord


OUTPUT_NAME_PATTERN = re.compile(r"^EC_0\d{2}\.json$")
EXPECTED_OUTPUT_NAMES = {f"EC_{index:03d}.json" for index in range(1, 51)}


def _trace_summary() -> dict[str, Any]:
    trace_file = LOG_DIR / "trace.jsonl"
    records: list[dict[str, Any]] = []
    if trace_file.exists():
        for line in trace_file.read_text(encoding="utf-8").splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    run_ids = {record.get("run_id") for record in records if record.get("run_id")}
    case_end_records = [record for record in records if record.get("event") == "case_end"]
    return {
        "run_id": next(iter(run_ids)) if len(run_ids) == 1 else "unknown",
        "started_at": (records[0].get("ts") or records[0].get("timestamp"))
        if records
        else None,
        "finished_at": (records[-1].get("ts") or records[-1].get("timestamp"))
        if records
        else None,
        "cases_total": len({record.get("case_id") for record in case_end_records}),
        "cases_passed": sum(
            record.get("status") == "success" for record in case_end_records
        ),
        "repair_rounds": sum(record.get("event") == "repair" for record in records),
    }


def generate_metadata() -> Path:
    try:
        framework_version = importlib.metadata.version("langgraph")
    except importlib.metadata.PackageNotFoundError:
        framework_version = "unknown"

    metadata = {
        "cohort": "K4",
        "starter_repo": "K4-3HQN-Multi-Agent-A2A",
        "policy_version": POLICY_VERSION,
        "framework": "langgraph",
        "framework_version": framework_version,
        "runtime": {
            "language": "python",
            "version": platform.python_version(),
            "os": platform.platform(),
        },
        "models": [
            {
                "role": "all_agents",
                "model_name": LLM_MODEL,
                "parameter_size_b": LLM_PARAM_SIZE_B,
                "provider": LLM_PROVIDER,
                "temperature": LLM_TEMPERATURE,
                "max_tokens": LLM_MAX_TOKENS,
                "seed": LLM_SEED,
            }
        ],
        "agents": [
            "coordinator",
            "customer",
            "order_product",
            "payment",
            "delivery",
            "policy",
            "verifier",
        ],
        "run": _trace_summary(),
    }

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    metadata_file = LOG_DIR / "metadata.json"
    metadata_file.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return metadata_file


def _validate_submission_outputs(files: list[Path]) -> None:
    for output_file in files:
        try:
            output = CaseOutput.model_validate_json(
                output_file.read_text(encoding="utf-8")
            )
        except Exception as exc:
            raise ValueError(f"invalid output schema in {output_file.name}: {exc}") from exc
        if f"{output.case_id}.json" != output_file.name:
            raise ValueError(
                f"case_id/file mismatch: {output.case_id!r} vs {output_file.name!r}"
            )


def _validate_submission_trace() -> None:
    trace_file = LOG_DIR / "trace.jsonl"
    if not trace_file.exists():
        raise ValueError("submission requires logging/trace.jsonl")

    records: list[TraceRecord] = []
    for line_number, line in enumerate(
        trace_file.read_text(encoding="utf-8").splitlines(), start=1
    ):
        try:
            records.append(TraceRecord.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"invalid trace record at line {line_number}: {exc}") from exc

    if len(records) < 400:
        raise ValueError(f"submission trace requires at least 400 events; found {len(records)}")
    run_ids = {record.run_id for record in records}
    if len(run_ids) != 1:
        raise ValueError(f"submission trace requires one run_id; found {sorted(run_ids)}")
    if [record.seq for record in records] != list(range(1, len(records) + 1)):
        raise ValueError("submission trace sequence must be contiguous from 1")

    successful_cases = {
        record.case_id
        for record in records
        if record.event == "case_end"
        and (record.model_extra or {}).get("status") == "success"
    }
    expected_cases = {f"EC_{index:03d}" for index in range(1, 51)}
    if successful_cases != expected_cases:
        raise ValueError(
            "submission trace requires 50 successful case_end events; "
            f"missing={sorted(expected_cases - successful_cases)}"
        )


def package_submission(zip_output_path: Path = BASE_DIR / "submission.zip") -> Path:
    matching_files = sorted(
        path
        for path in OUTPUT_DIR.glob("*.json")
        if OUTPUT_NAME_PATTERN.fullmatch(path.name)
    )
    actual_names = {path.name for path in matching_files}
    if actual_names != EXPECTED_OUTPUT_NAMES:
        missing = sorted(EXPECTED_OUTPUT_NAMES - actual_names)
        unexpected = sorted(actual_names - EXPECTED_OUTPUT_NAMES)
        raise ValueError(
            "submission requires exactly 50 outputs EC_001.json..EC_050.json; "
            f"missing={missing}, unexpected={unexpected}"
        )

    _validate_submission_outputs(matching_files)
    _validate_submission_trace()
    generate_metadata()
    with zipfile.ZipFile(zip_output_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for output_file in matching_files:
            archive.write(output_file, arcname=f"output/{output_file.name}")

    return zip_output_path


if __name__ == "__main__":
    archive_path = package_submission()
    print(f"Created submission package: {archive_path}")
