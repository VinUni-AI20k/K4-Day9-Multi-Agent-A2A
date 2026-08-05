import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from src.agents.policy import PolicyAgent
from src.policy.rules import build_evidence_ids, decide


CASES = json.loads((Path(__file__).parent / "fixtures" / "facts" / "policy_cases.json").read_text(encoding="utf-8"))


def objects(case):
    o = NS(order_status=case["status"], item_count=case.get("items", 1), seller_count=case.get("sellers", 1),
           category_count=case.get("categories", 1), freight_total_brl=case.get("freight", 10.0))
    p = NS(payment_total_brl=case.get("paid", 100.0), payment_row_count=case.get("payments", 1),
           reconciled=case.get("reconciled", True))
    d = NS(is_late_delivery=case.get("late", False), late_handoff_seller_ids=case.get("late_sellers", []),
           delivery_variance_hours=case.get("variance", -2.0), carrier_handoff_at=case.get("carrier", "2024-01-01 00:00:00"))
    c = NS(is_repeat_customer=case.get("repeat", False))
    b = NS(found=case.get("found", True), order_id="ORDER1", items=[NS(order_item_id=i) for i in range(1, 8)],
           payments=[NS(payment_sequential=i) for i in range(1, 8)])
    return o, p, d, c, b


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
    assert result.secondary_issues == ["multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories"]
    assert result.resolution_actions == ["issue_full_refund", "verify_refund_completion", "coordinate_multi_seller_case", "verify_payment_allocation"]


def test_valid_split_excludes_payment_allocation():
    o, p, d, c, b = objects({"status": "delivered", "payments": 2, "reconciled": True})
    result = decide(o, p, d, c, bundle=b)
    assert "verify_payment_allocation" not in result.resolution_actions


def test_evidence_is_grounded_limited_and_responsible_seller_only():
    o, p, d, c, b = objects({"status": "delivered", "late": True, "late_sellers": ["S1"], "variance": 5})
    result = decide(o, p, d, c, bundle=b)
    assert build_evidence_ids(b, result) == [
        "order:ORDER1", "item:ORDER1:1", "item:ORDER1:2", "item:ORDER1:3", "item:ORDER1:4", "item:ORDER1:5",
        "payment:ORDER1:1", "payment:ORDER1:2", "payment:ORDER1:3", "payment:ORDER1:4", "payment:ORDER1:5",
        "seller:S1", "policy:SELLER_HANDOFF_AFTER_LIMIT",
    ]


def test_llm_can_only_add_rationale_and_conflict_penalty():
    o, p, d, c, b = objects({"status": "canceled", "paid": 25})
    agent = PolicyAgent(lambda _: {"rationale": "Grounded explanation", "conflicts": ["status conflict"],
                                   "primary_issue": "unsupported_late_claim", "recommended_refund_brl": 0})
    result, handoff = agent.run({
        "case_id": "EC_001", "bundle": b, "customer": c,
        "order_facts": o, "payment": p, "delivery": d,
    })
    assert result.primary_issue == "canceled_order_paid"
    assert result.recommended_refund_brl == 25
    assert result.rationale == "Grounded explanation"
    assert result.confidence == 0.9
    assert handoff["missing_or_conflicting"] == ["status conflict"]


def test_policy_agent_emits_graph_trace_events():
    class Trace:
        def __init__(self): self.events = []
        def emit(self, event, **fields): self.events.append((event, fields))

    class LLM:
        def invoke(self, prompt):
            return NS(content='{"rationale":"ok","conflicts":[]}')

    o, p, d, c, b = objects({"status": "delivered"})
    trace = Trace()
    result, _ = PolicyAgent(LLM(), trace).run({
        "case_id": "EC_002", "bundle": b, "customer": c,
        "order_facts": o, "payment": p, "delivery": d,
    })
    assert result.rationale == "ok"
    assert [event for event, _ in trace.events] == ["agent_start", "policy_decision", "handoff", "agent_end"]
