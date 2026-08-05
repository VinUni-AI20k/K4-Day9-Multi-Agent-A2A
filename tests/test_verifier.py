"""Verifier gates. Each test breaks exactly one invariant and expects its code."""

from __future__ import annotations

import copy

import pytest

from src.agents.verifier import VerifierAgent
from tests.factory import make_bundle, make_item, make_payment

VERIFIER = VerifierAgent()


def base_payload() -> dict:
    return {
        "case_id": "EC_001",
        "case_assessment": {
            "primary_issue": "late_delivery_logistics",
            "secondary_issues": ["multi_item_order"],
            "case_status": "action_required",
            "confidence": 0.9,
        },
        "affected_entities": {
            "order_ids": ["o1"],
            "item_ids": ["o1:1", "o1:2"],
            "seller_ids": ["s1"],
            "payment_ids": ["o1:1"],
        },
        "customer_context": {"customer_unique_id": "u1", "related_order_ids": ["sib1"]},
        "product_context": {"product_ids": ["p1"], "category_names": ["auto"]},
        "delivery_analysis": {
            "delivered_at": "2018-03-14 10:00:00",
            "estimated_delivery_at": "2018-03-12 00:00:00",
            "carrier_handoff_at": "2018-03-05 10:00:00",
            "delivery_variance_hours": 58.0,
            "seller_handoff_analysis": [],
            "late_handoff_seller_ids": [],
        },
        "payment_reconciliation": {
            "currency": "BRL",
            "item_total_brl": 160.0,
            "freight_total_brl": 40.0,
            "expected_total_brl": 200.0,
            "payment_total_brl": 200.0,
            "difference_brl": 0.0,
            "reconciled": True,
            "payment_types": ["credit_card"],
        },
        "root_cause_analysis": {
            "ranked_causes": [{"cause_code": "CARRIER_DELIVERED_AFTER_ESTIMATE", "rank": 1}],
            "responsible_parties": [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}],
        },
        "evidence_ids": ["order:o1", "item:o1:1", "policy:CARRIER_DELIVERED_AFTER_ESTIMATE"],
        "financial_resolution": {"currency": "BRL", "recommended_refund_brl": 40.0},
        "resolution_actions": ["refund_freight", "review_carrier_delay", "verify_refund_completion"],
    }


def base_bundle():
    return make_bundle(
        order=None,
        items=[make_item(order_item_id=1, price=80.0, freight_value=20.0),
               make_item(order_item_id=2, price=80.0, freight_value=20.0)],
        payments=[make_payment(payment_value=200.0)],
        sibling_order_ids=["sib1"],
    )


def codes(errors: list[str]) -> set[str]:
    return {e.split(":")[0] for e in errors}


def test_clean_payload_passes_every_gate():
    assert VERIFIER.run("EC_001", base_payload(), base_bundle()) == []


def test_g3_catches_array_overflow():
    payload = base_payload()
    payload["affected_entities"]["seller_ids"] = ["s1", "s2", "s3", "s4"]
    assert "G3_ARRAY_LIMIT_SELLER" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g5_catches_bad_evidence_format():
    payload = base_payload()
    payload["evidence_ids"].append("customer:u1")
    assert "G5_EVIDENCE_FORMAT" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g6_catches_unrounded_money():
    payload = base_payload()
    payload["financial_resolution"]["recommended_refund_brl"] = 40.123
    assert "G6_ROUNDING" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g7_requires_nulls_when_there_are_no_items():
    payload = base_payload()
    bundle = make_bundle(order=None, items=[], payments=[make_payment(payment_value=200.0)], product_categories={})
    errors = VERIFIER.run("EC_001", payload, bundle)
    assert any(e.startswith("G7_NULL_MISMATCH") for e in errors)


def test_g8_catches_status_refund_mismatch():
    payload = base_payload()
    payload["case_assessment"]["case_status"] = "no_action"
    assert "G8_STATUS_REFUND_MISMATCH" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g8_catches_history_leaking_into_affected_entities():
    payload = base_payload()
    payload["affected_entities"]["order_ids"] = ["o1", "sib1"]
    assert "G8_HISTORY_IN_AFFECTED" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g8_catches_wrong_responsible_party():
    payload = base_payload()
    payload["root_cause_analysis"]["responsible_parties"] = [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]
    assert "G8_PARTY_MISMATCH" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g9_catches_secondary_issue_reordering():
    payload = base_payload()
    payload["case_assessment"]["secondary_issues"] = ["split_payment", "multi_item_order"]
    assert "G9_ORDER_SECONDARY" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g9_catches_wrong_main_action():
    payload = base_payload()
    payload["resolution_actions"] = ["issue_full_refund", "review_carrier_delay"]
    assert "G9_ORDER_ACTION" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g9_catches_bad_timestamp_format():
    payload = base_payload()
    payload["delivery_analysis"]["delivered_at"] = "14/03/2018"
    assert "G9_TIMESTAMP_FORMAT" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g10_recomputes_money_from_source_rows():
    payload = base_payload()
    payload["payment_reconciliation"]["payment_total_brl"] = 999.0
    assert "G10_RECOMPUTE_PAYMENT" in codes(VERIFIER.run("EC_001", payload, base_bundle()))


def test_g11_catches_handoff_with_the_wrong_ticket_id():
    class FakeHandoff:
        ticket_id = "o1"

    errors = VERIFIER.run("EC_001", base_payload(), base_bundle(), [FakeHandoff()])
    assert "G11_TICKET_ID" in codes(errors)
