"""Policy engine: 20 hand-built fact fixtures plus agent-level guarantees.

These tests deliberately use lightweight namespaces instead of the datastore:
``rules.decide`` is a pure function, so it must be provable without any CSV.
"""

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from src.agents.policy import PolicyAgent, detect_clarifications
from src.llm import LLMClient, ReviewResult
from src.policy.rules import build_evidence_ids, decide

CASES = json.loads((Path(__file__).parent / "fixtures" / "facts" / "policy_cases.json").read_text(encoding="utf-8"))


def objects(case):
    o = NS(order_status=case["status"], item_count=case.get("items", 1), seller_count=case.get("sellers", 1),
           category_count=case.get("categories", 1), freight_total_brl=case.get("freight", 10.0))
    p = NS(payment_total_brl=case.get("paid", 100.0), payment_row_count=case.get("payments", 1),
           reconciled=case.get("reconciled", True))
    d = NS(is_late_delivery=case.get("late", False), late_handoff_seller_ids=case.get("late_sellers", []),
           delivery_variance_hours=case.get("variance", -2.0),
           carrier_handoff_at=case.get("carrier", "2024-01-01 00:00:00"),
           estimated_delivery_at=case.get("estimated", "2024-01-02 00:00:00"))
    c = NS(is_repeat_customer=case.get("repeat", False))
    b = NS(found=case.get("found", True), order_id="ORDER1", items=[NS(order_item_id=i) for i in range(1, 8)],
           payments=[NS(payment_sequential=i) for i in range(1, 8)])
    return o, p, d, c, b


class StubLLM(LLMClient):
    """Reviewer stub that returns a fixed verdict without any network call."""

    def __init__(self, conflicts=None):
        self._conflicts = conflicts or []

    def review(self, agent, question, facts, raw):
        return ReviewResult(agree=not self._conflicts, conflicts=list(self._conflicts), backend="stub")


class RecordingTrace:
    def __init__(self):
        self.events = []

    def emit(self, event, case_id=None, **fields):
        self.events.append(event)

    def emit_handoff(self, handoff, latency_ms=None):
        self.events.append("handoff")


# ---------------------------------------------------------------------------
# Pure rule engine
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=lambda x: x["name"])
def test_twenty_policy_fixtures(case):
    o, p, d, c, b = objects(case)
    result = decide(o, p, d, c, bundle=b)
    assert result.primary_issue == case["expected"]
    assert result.case_status == ("action_required" if result.recommended_refund_brl > 0 else "no_action")
    assert result.ranked_causes[0].rank == 1
    assert len(result.resolution_actions) <= 5
    assert 0.05 <= result.confidence <= 1.0
    if case.get("found") is False:
        assert result.confidence == 0.1


def test_precedence_secondary_order_and_action_order():
    case = {"status": "canceled", "paid": 50, "late": True, "late_sellers": ["S1"],
            "items": 2, "sellers": 2, "payments": 2, "repeat": True, "categories": 2}
    o, p, d, c, b = objects(case)
    result = decide(o, p, d, c, bundle=b)
    assert result.primary_issue == "canceled_order_paid"
    assert result.secondary_issues == [
        "multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories"
    ]
    assert result.resolution_actions == [
        "issue_full_refund", "verify_refund_completion", "coordinate_multi_seller_case", "verify_payment_allocation"
    ]


def test_valid_split_excludes_payment_allocation():
    o, p, d, c, b = objects({"status": "delivered", "payments": 2, "reconciled": True})
    result = decide(o, p, d, c, bundle=b)
    assert result.primary_issue == "valid_split_payment"
    assert "verify_payment_allocation" not in result.resolution_actions


def test_ranked_causes_are_one_per_issue_except_seller_lateness():
    """Only late_delivery_seller carries a second, equally grounded cause.

    A seller-late order is both "handed over after the limit" and "delivered
    after the estimate"; every other issue maps 1:1 onto its code.
    """
    for case in CASES:
        o, p, d, c, b = objects(case)
        result = decide(o, p, d, c, bundle=b)
        if result.primary_issue == "late_delivery_seller":
            assert [rc.cause_code for rc in result.ranked_causes] == [
                "SELLER_HANDOFF_AFTER_LIMIT",
                "CARRIER_DELIVERED_AFTER_ESTIMATE",
            ]
            assert [rc.rank for rc in result.ranked_causes] == [1, 2]
        else:
            assert len(result.ranked_causes) == 1
            assert result.ranked_causes[0].rank == 1


def test_evidence_policy_id_uses_the_rank_one_cause():
    o, p, d, c, b = objects({"status": "delivered", "late": True, "late_sellers": ["S1"], "variance": 5})
    result = decide(o, p, d, c, bundle=b)
    assert build_evidence_ids(b, result)[-1] == "policy:SELLER_HANDOFF_AFTER_LIMIT"


def test_zero_freight_is_not_treated_as_missing():
    o, p, d, c, b = objects({"status": "delivered", "late": True, "variance": 5, "freight": 0.0})
    result = decide(o, p, d, c, bundle=b)
    assert result.primary_issue == "late_delivery_logistics"
    assert result.recommended_refund_brl == 0.0
    assert result.case_status == "no_action"


def test_confidence_is_keyed_to_the_primary_issue():
    """README's single concrete value is 0.92 on a late_delivery_seller case."""
    from src.policy.rules import BASE_CONFIDENCE

    expected = {
        "canceled_order_paid": ({"status": "canceled", "paid": 50}, 0.95),
        "unavailable_order_paid": ({"status": "unavailable", "paid": 50}, 0.95),
        "late_delivery_seller": ({"status": "delivered", "late": True, "variance": 5, "late_sellers": ["S1"]}, 0.92),
        "late_delivery_logistics": ({"status": "delivered", "late": True, "variance": 5}, 0.90),
        "valid_split_payment": ({"status": "delivered", "payments": 2}, 0.88),
        "unsupported_late_claim": ({"status": "delivered"}, 0.85),
    }
    for issue, (case, value) in expected.items():
        result = decide(*objects(case)[:4], bundle=objects(case)[4])
        assert result.primary_issue == issue
        assert result.confidence == value == BASE_CONFIDENCE[issue]


def test_missing_order_keeps_the_floor_confidence():
    o, p, d, c, b = objects({"status": "delivered", "found": False})
    assert decide(o, p, d, c, bundle=b).confidence == 0.10


def test_evidence_is_grounded_limited_and_responsible_seller_only():
    o, p, d, c, b = objects({"status": "delivered", "late": True, "late_sellers": ["S1"], "variance": 5})
    result = decide(o, p, d, c, bundle=b)
    assert build_evidence_ids(b, result) == [
        "order:ORDER1", "item:ORDER1:1", "item:ORDER1:2", "item:ORDER1:3", "item:ORDER1:4", "item:ORDER1:5",
        "payment:ORDER1:1", "payment:ORDER1:2", "payment:ORDER1:3", "payment:ORDER1:4", "payment:ORDER1:5",
        "seller:S1", "policy:SELLER_HANDOFF_AFTER_LIMIT",
    ]


def test_evidence_is_empty_when_order_is_missing():
    o, p, d, c, b = objects({"status": "delivered", "found": False})
    assert build_evidence_ids(b, decide(o, p, d, c, bundle=b)) == []


# ---------------------------------------------------------------------------
# Negotiation triggers
# ---------------------------------------------------------------------------


def test_late_delivery_without_late_seller_triggers_delivery_clarification():
    o, p, d, _, _ = objects({"status": "delivered", "late": True, "variance": 5})
    reasons = [r.reason for r in detect_clarifications(o, p, d)]
    assert "late_delivery_without_late_seller" in reasons


def test_terminal_status_with_dates_triggers_clarification():
    o, p, d, _, _ = objects({"status": "canceled", "paid": 30})
    reasons = [r.reason for r in detect_clarifications(o, p, d)]
    assert "terminal_status_with_delivery_dates" in reasons


def test_paid_order_without_items_triggers_clarification():
    o, p, d, _, _ = objects({"status": "unavailable", "items": 0, "paid": 30})
    reasons = [r.reason for r in detect_clarifications(o, p, d)]
    assert "paid_order_without_items" in reasons


def test_clean_case_needs_no_negotiation():
    o, p, d, _, _ = objects({"status": "delivered", "estimated": None})
    assert detect_clarifications(o, p, d) == []


# ---------------------------------------------------------------------------
# Agent wrapper
# ---------------------------------------------------------------------------


def _state(case, case_id="EC_001"):
    """Agent-level tests use real contract models: Handoff.facts is typed."""
    from tests.factory import make_bundle, make_delivery, make_customer_context, make_order_facts, make_payment_recon

    late = case.get("late", False)
    variance = case.get("variance", -2.0)
    return {
        "case_id": case_id,
        "bundle": make_bundle(),
        "customer": make_customer_context(is_repeat_customer=case.get("repeat", False)),
        "order_facts": make_order_facts(
            order_status=case["status"],
            item_count=case.get("items", 1),
            seller_count=case.get("sellers", 1),
            category_count=case.get("categories", 1),
            freight_total_brl=case.get("freight", 10.0),
        ),
        "payment": make_payment_recon(
            payment_total_brl=case.get("paid", 100.0),
            payment_row_count=case.get("payments", 1),
            reconciled=case.get("reconciled", True),
        ),
        "delivery": make_delivery(
            is_late_delivery=late,
            late_handoff_seller_ids=case.get("late_sellers", []),
            delivery_variance_hours=variance,
            estimated_delivery_at=case.get("estimated", "2018-03-12 00:00:00"),
        ),
    }


def test_reviewer_cannot_change_the_decision():
    state = _state({"status": "canceled", "paid": 25})
    agent = PolicyAgent(llm=StubLLM(conflicts=["status conflict"]), trace=RecordingTrace())
    decision, handoff, _ = agent.run(state)
    assert decision.primary_issue == "canceled_order_paid"
    assert decision.recommended_refund_brl == 25
    assert handoff.missing_or_conflicting == ["status conflict"]
    # Conflict costs confidence but never changes the outcome.
    assert decision.confidence == 0.90


def test_no_conflict_keeps_the_base_confidence():
    decision, handoff, _ = PolicyAgent(llm=StubLLM(), trace=RecordingTrace()).run(_state({"status": "delivered"}))
    assert handoff.missing_or_conflicting == []
    assert decision.confidence == 0.85


def test_policy_agent_emits_expected_trace_events():
    trace = RecordingTrace()
    PolicyAgent(llm=StubLLM(), trace=trace).run(_state({"status": "delivered", "estimated": None}, "EC_002"))
    assert trace.events == ["agent_start", "policy_decision", "handoff", "agent_end"]


def test_negotiation_emits_extra_handoffs():
    trace = RecordingTrace()
    PolicyAgent(llm=StubLLM(), trace=trace).run(_state({"status": "canceled", "paid": 30}, "EC_003"))
    # The clarification request to delivery_agent adds a handoff before the decision.
    assert trace.events.count("handoff") == 2
