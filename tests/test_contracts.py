from __future__ import annotations

import pytest
from pydantic import ValidationError

from dispute_resolution.schemas.case import CaseInput
from dispute_resolution.schemas.handoffs import CustomerFacts, CustomerHandoff


def test_input_rejects_wrong_policy(case_json):
    case_json["policy_version"] = "EC_POLICY_V1"
    with pytest.raises(ValidationError):
        CaseInput.model_validate(case_json)


def test_handoff_rejects_extra_fields_and_protocol_mismatch():
    common = {
        "run_id": "run-test",
        "case_id": "EC_001",
        "facts": CustomerFacts(customer_unique_id="customer", related_order_ids=[]),
        "rationale_summary": "Verified customer identity.",
        "started_at": "2026-08-05T06:00:00+00:00",
        "completed_at": "2026-08-05T06:00:01+00:00",
    }
    with pytest.raises(ValidationError):
        CustomerHandoff(**common, protocol_version="2.0")
    with pytest.raises(ValidationError):
        CustomerHandoff(**common, unexpected="not allowed")

