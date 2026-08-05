"""CLI for single-case, full-batch, and read-only submission validation."""

from __future__ import annotations

import argparse
import json
import platform
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from .config import (
    EXPECTED_CASE_COUNT,
    MODEL_NAME,
    MODEL_PARAMETER_SIZE_BILLION,
    MODEL_RUNTIME_BACKEND,
    MODEL_USAGE,
    POLICY_VERSION,
    USE_LOCAL_LLM,
)
from .coordinator import CoordinatorAgent
from .data_repository import OlistRepository
from .local_model import build_local_model_client
from .schemas import InputCase, InvestigationError
from .tracing import TraceWriter
from .verifier import VerifierAgent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case", metavar="EC_NNN", help="Run one real input case.")
    mode.add_argument("--all", action="store_true", help="Regenerate all 50 cases.")
    mode.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate current outputs without changing them or the trace.",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--input-dir", type=Path, default=Path("input"))
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--trace", type=Path, default=Path("trace.jsonl"))
    parser.add_argument("--metadata", type=Path, default=Path("metadata.json"))
    parser.add_argument(
        "--zip",
        dest="zip_path",
        type=Path,
        help="After success, create a ZIP containing output/EC_001.json ... EC_050.json.",
    )
    return parser


def run(args: argparse.Namespace) -> dict[str, int]:
    repo = OlistRepository(args.data_dir)
    all_cases = _load_cases(args.input_dir)
    if args.validate_only:
        counts, output_paths = validate_submission(all_cases, args.output_dir, repo)
        if args.zip_path:
            _write_zip(args.zip_path, output_paths)
        _print_summary(counts)
        print("Submission validation: PASSED")
        return counts

    if args.case:
        case_entry = next(
            ((path, case) for path, case in all_cases if case.case_id == args.case),
            None,
        )
        if case_entry is None:
            raise InvestigationError(f"Input case not found: {args.case}")
        if args.zip_path:
            raise InvestigationError("--zip is only valid with --all or --validate-only")
        selected_cases = [case_entry]
        clean_output = False
    else:
        if len(all_cases) != EXPECTED_CASE_COUNT:
            raise InvestigationError(
                f"Expected exactly {EXPECTED_CASE_COUNT} inputs, found {len(all_cases)}"
            )
        selected_cases = all_cases
        clean_output = True

    args.output_dir.mkdir(parents=True, exist_ok=True)
    if clean_output:
        _clean_output_directory(args.output_dir)

    coordinator = CoordinatorAgent(
        repo,
        TraceWriter(args.trace, reset=True),
        local_model=build_local_model_client(),
    )
    counts: Counter[str] = Counter()
    for source_path, input_case in selected_cases:
        case = input_case.model_dump(mode="python")
        output = coordinator.investigate(case)
        _write_output(args.output_dir / source_path.name, output)
        counts[output["case_assessment"]["primary_issue"]] += 1

    output_paths = [args.output_dir / path.name for path, _ in selected_cases]
    if args.all:
        validated_counts, output_paths = validate_submission(
            all_cases, args.output_dir, repo
        )
        counts = Counter(validated_counts)
        trace_lines = args.trace.read_text(encoding="utf-8").splitlines()
        if len(trace_lines) != EXPECTED_CASE_COUNT:
            raise InvestigationError(
                f"Expected {EXPECTED_CASE_COUNT} trace lines, found {len(trace_lines)}"
            )

    _write_metadata(args.metadata, len(selected_cases), counts)
    if args.zip_path:
        _write_zip(args.zip_path, output_paths)
    _print_summary(dict(counts))
    return dict(sorted(counts.items()))


def _load_cases(input_dir: Path) -> list[tuple[Path, InputCase]]:
    paths = sorted(input_dir.glob("EC_*.json"))
    if not paths:
        raise InvestigationError(f"No EC_*.json files found in {input_dir}")
    cases: list[tuple[Path, InputCase]] = []
    seen: set[str] = set()
    for path in paths:
        case = InputCase.model_validate_json(path.read_text(encoding="utf-8-sig"))
        if case.case_id != path.stem:
            raise InvestigationError(f"Case ID does not match filename: {path}")
        if case.case_id in seen:
            raise InvestigationError(f"Duplicate case_id: {case.case_id}")
        seen.add(case.case_id)
        cases.append((path, case))
    return cases


def _clean_output_directory(output_dir: Path) -> None:
    resolved_output = output_dir.resolve()
    for path in output_dir.iterdir():
        if path.resolve().parent != resolved_output:
            raise InvestigationError(f"Unsafe output path: {path}")
        if path.is_dir():
            raise InvestigationError(f"Unexpected directory in output: {path.name}")
        if path.suffix == ".json" or path.name == ".gitkeep":
            path.unlink()
        else:
            raise InvestigationError(f"Unexpected file in output: {path.name}")


def _write_output(path: Path, output: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def validate_submission(
    cases: list[tuple[Path, InputCase]], output_dir: Path, repo: OlistRepository
) -> tuple[dict[str, int], list[Path]]:
    expected = [f"EC_{number:03}.json" for number in range(1, EXPECTED_CASE_COUNT + 1)]
    all_paths = sorted(output_dir.iterdir()) if output_dir.is_dir() else []
    actual = [path.name for path in all_paths]
    valid_file_types = all(
        path.is_file() and path.suffix == ".json" for path in all_paths
    )
    if actual != expected or not valid_file_types:
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        raise InvestigationError(
            f"Invalid output directory; missing={missing}, extra={extra}"
        )

    cases_by_name = {path.name: case for path, case in cases}
    verifier = VerifierAgent()
    counts: Counter[str] = Counter()
    for path in all_paths:
        case = cases_by_name.get(path.name)
        if case is None:
            raise InvestigationError(f"No input corresponding to {path.name}")
        output = json.loads(path.read_text(encoding="utf-8"))
        verifier.verify(case.model_dump(mode="python"), output, repo)
        counts[output["case_assessment"]["primary_issue"]] += 1
    return dict(sorted(counts.items())), all_paths


def _write_zip(zip_path: Path, output_paths: list[Path]) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output_paths):
            archive.write(path, arcname=f"output/{path.name}")
    with zipfile.ZipFile(zip_path) as archive:
        expected = [
            f"output/EC_{number:03}.json"
            for number in range(1, EXPECTED_CASE_COUNT + 1)
        ]
        if archive.namelist() != expected or archive.testzip() is not None:
            raise InvestigationError("Generated ZIP failed member or CRC validation")


def _write_metadata(path: Path, case_count: int, counts: Counter[str]) -> None:
    metadata = {
        "system_name": "Olist Multi-Agent Dispute Resolution",
        "policy_version": POLICY_VERSION,
        "framework": "Python deterministic multi-agent workflow",
        "runtime": f"Python {platform.python_version()}",
        "model": {
            "name": MODEL_NAME,
            "parameter_size_billion": MODEL_PARAMETER_SIZE_BILLION,
            "execution": "local",
            "runtime_backend": MODEL_RUNTIME_BACKEND,
            "enabled": USE_LOCAL_LLM,
            "usage": MODEL_USAGE,
        },
        "case_count": case_count,
        "primary_issue_counts": dict(sorted(counts.items())),
    }
    path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _print_summary(counts: dict[str, int]) -> None:
    total = sum(counts.values())
    print(f"Total cases: {total}")
    print(f"Passed: {total}")
    print("Failed: 0")
    print("Primary issue distribution:")
    for issue in (
        "canceled_order_paid",
        "unavailable_order_paid",
        "late_delivery_seller",
        "late_delivery_logistics",
        "valid_split_payment",
        "unsupported_late_claim",
    ):
        print(f"- {issue}: {counts.get(issue, 0)}")


def main(argv: list[str] | None = None) -> int:
    try:
        run(build_parser().parse_args(argv))
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
