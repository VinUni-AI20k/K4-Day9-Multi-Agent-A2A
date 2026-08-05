from __future__ import annotations

import copy
import json
import zipfile

import pytest

from src.runner import _load_cases, validate_submission
from src.schemas import InvestigationError
from src.verifier import VerifierAgent
from tests._support import ROOT, get_repo, load_case, load_output


def assert_rejected(output: dict, match: str | None = None) -> None:
    with pytest.raises(InvestigationError, match=match):
        VerifierAgent().verify(load_case("EC_002"), output, get_repo())


def test_all_50_outputs_match_schema_sources_and_policy() -> None:
    counts, paths = validate_submission(
        _load_cases(ROOT / "input"), ROOT / "output", get_repo()
    )
    assert len(paths) == 50
    assert sum(counts.values()) == 50
    assert len(counts) == 6


def test_verifier_rejects_confidence_above_one() -> None:
    output = copy.deepcopy(load_output("EC_002"))
    output["case_assessment"]["confidence"] = 1.1
    assert_rejected(output, "schema validation failed")


def test_verifier_rejects_refund_status_mismatch() -> None:
    output = copy.deepcopy(load_output("EC_002"))
    output["case_assessment"]["case_status"] = "no_action"
    assert_rejected(output, "case_status")


def test_verifier_rejects_false_evidence() -> None:
    output = copy.deepcopy(load_output("EC_002"))
    output["evidence_ids"].append("transaction:not-real")
    assert_rejected(output, "evidence")


def test_verifier_rejects_array_over_limit() -> None:
    output = copy.deepcopy(load_output("EC_002"))
    output["affected_entities"]["seller_ids"] = ["seller"] * 4
    assert_rejected(output, "schema validation failed")


def test_verifier_rejects_policy_root_cause_mismatch() -> None:
    output = copy.deepcopy(load_output("EC_002"))
    output["root_cause_analysis"]["ranked_causes"][0]["cause_code"] = (
        "DELIVERY_WITHIN_ESTIMATE"
    )
    assert_rejected(output, "root cause")


def test_verifier_rejects_late_seller_with_empty_seller_list() -> None:
    output = copy.deepcopy(load_output("EC_002"))
    output["delivery_analysis"]["late_handoff_seller_ids"] = []
    assert_rejected(output)


def test_trace_has_exactly_one_structured_line_per_case() -> None:
    events = [
        json.loads(line)
        for line in (ROOT / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(events) == 50
    assert [event["case_id"] for event in events] == [
        f"EC_{number:03}" for number in range(1, 51)
    ]
    assert all(len(event["steps"]) == 6 for event in events)
    assert all(event["steps"][-1]["status"] == "passed" for event in events)


def test_zip_contains_exact_output_prefixed_members() -> None:
    with zipfile.ZipFile(ROOT / "output.zip") as archive:
        members = archive.namelist()
        assert archive.testzip() is None
    assert members == [
        f"output/EC_{number:03}.json" for number in range(1, 51)
    ]

