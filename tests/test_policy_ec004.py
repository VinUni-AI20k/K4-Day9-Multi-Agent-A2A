from __future__ import annotations

from copy import deepcopy

from src.constants import CURRENCY
from src.policy.engine import apply_policy_v2
from src.schema.builder import build_output
from src.schema.verifier import verify_output
from tests.fixtures.ec_004 import (
    CASE_ID,
    EXPECTED_CASE_STATUS,
    EXPECTED_MAIN_ACTION,
    EXPECTED_PRIMARY,
    EXPECTED_ROOT_CAUSE,
    EXPECTED_SECONDARY,
    ORDER_ID,
)

SELLER_ID = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
PRODUCT_ID_1 = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
PRODUCT_ID_2 = "cccccccccccccccccccccccccccccccc"
CUSTOMER_UNIQUE_ID = "dddddddddddddddddddddddddddddddd"


def _case_input() -> dict:
    return {
        "case_id": CASE_ID,
        "customer_request": {
            "language": "vi",
            "message": "Mock EC_004 policy test",
            "claimed_order_id": ORDER_ID,
        },
        "investigation_scope": {
            "include_customer_history": True,
            "include_product_context": True,
        },
        "policy_version": "EC_POLICY_V2",
    }


def _ec004_context() -> dict:
    items = [
        {
            "order_id": ORDER_ID,
            "order_item_id": "1",
            "product_id": PRODUCT_ID_1,
            "seller_id": SELLER_ID,
            "shipping_limit_date": "2018-02-01 10:00:00",
            "price": "50.00",
            "freight_value": "5.00",
        },
        {
            "order_id": ORDER_ID,
            "order_item_id": "2",
            "product_id": PRODUCT_ID_2,
            "seller_id": SELLER_ID,
            "shipping_limit_date": "2018-02-01 10:00:00",
            "price": "50.00",
            "freight_value": "5.00",
        },
    ]
    payments = [
        {
            "order_id": ORDER_ID,
            "payment_sequential": "1",
            "payment_type": "credit_card",
            "payment_value": "110.00",
        }
    ]
    return {
        "case_input": _case_input(),
        "order": {
            "order_id": ORDER_ID,
            "order_status": "canceled",
        },
        "items": items,
        "payments": payments,
        "delivery": {
            "delivered_at": None,
            "estimated_delivery_at": None,
            "carrier_handoff_at": None,
            "delivery_variance_hours": None,
            "seller_handoff_analysis": [],
            "late_handoff_seller_ids": [],
        },
        "payment_recon": {
            "currency": CURRENCY,
            "item_total_brl": 100.0,
            "freight_total_brl": 10.0,
            "expected_total_brl": 110.0,
            "payment_total_brl": 110.0,
            "difference_brl": 0.0,
            "reconciled": True,
            "payment_types": ["credit_card"],
        },
        "customer": {
            "customer_unique_id": CUSTOMER_UNIQUE_ID,
            "related_order_ids": [],
        },
        "order_product": {
            "order_ids": [ORDER_ID],
            "item_ids": [f"{ORDER_ID}:1", f"{ORDER_ID}:2"],
            "seller_ids": [SELLER_ID],
            "product_ids": [PRODUCT_ID_1, PRODUCT_ID_2],
            "category_names": ["books", "books"],
        },
    }


def _build_verified_ec004_output() -> dict:
    context = _ec004_context()
    policy = apply_policy_v2(
        context["order"],
        context["items"],
        context["payments"],
        context["delivery"],
        context["payment_recon"],
        context["customer"],
        context["order_product"],
    )
    return build_output(
        context["case_input"],
        ORDER_ID,
        context["customer"],
        context["order_product"],
        context["delivery"],
        context["payment_recon"],
        policy,
        context["payments"],
    )


def test_ec004_policy_matches_required_fixture() -> None:
    context = _ec004_context()

    policy = apply_policy_v2(
        context["order"],
        context["items"],
        context["payments"],
        context["delivery"],
        context["payment_recon"],
        context["customer"],
        context["order_product"],
    )

    assert policy["primary_issue"] == EXPECTED_PRIMARY
    assert policy["secondary_issues"] == EXPECTED_SECONDARY
    assert policy["case_status"] == EXPECTED_CASE_STATUS
    assert policy["recommended_refund_brl"] == 110.0
    assert policy["ranked_causes"] == [
        {"cause_code": EXPECTED_ROOT_CAUSE, "rank": 1}
    ]
    assert policy["responsible_parties"] == [
        {"party_type": "platform", "party_id": "OLIST_PLATFORM"}
    ]
    assert policy["resolution_actions"][0] == EXPECTED_MAIN_ACTION
    assert policy["evidence_ids"] == [
        f"order:{ORDER_ID}",
        f"item:{ORDER_ID}:1",
        f"item:{ORDER_ID}:2",
        f"payment:{ORDER_ID}:1",
        f"policy:{EXPECTED_ROOT_CAUSE}",
    ]


def test_ec004_builder_output_passes_verifier() -> None:
    output = _build_verified_ec004_output()

    assert output["affected_entities"]["payment_ids"] == [f"{ORDER_ID}:1"]
    assert output["customer_context"]["related_order_ids"] == []
    assert verify_output(output) == []


def test_valid_split_payment_does_not_request_allocation_verification() -> None:
    context = _ec004_context()
    context["order"] = {"order_id": ORDER_ID, "order_status": "delivered"}
    context["items"] = context["items"][:1]
    context["payments"] = [
        {
            "order_id": ORDER_ID,
            "payment_sequential": "1",
            "payment_type": "voucher",
            "payment_value": "25.00",
        },
        {
            "order_id": ORDER_ID,
            "payment_sequential": "2",
            "payment_type": "credit_card",
            "payment_value": "30.00",
        },
    ]
    context["delivery"]["delivered_at"] = "2018-01-10 12:00:00"
    context["delivery"]["estimated_delivery_at"] = "2018-01-11 12:00:00"
    context["delivery"]["delivery_variance_hours"] = -24.0
    context["payment_recon"] = {
        "currency": CURRENCY,
        "item_total_brl": 50.0,
        "freight_total_brl": 5.0,
        "expected_total_brl": 55.0,
        "payment_total_brl": 55.0,
        "difference_brl": 0.0,
        "reconciled": True,
        "payment_types": ["voucher", "credit_card"],
    }
    context["order_product"]["item_ids"] = [f"{ORDER_ID}:1"]
    context["order_product"]["product_ids"] = [PRODUCT_ID_1]
    context["order_product"]["category_names"] = ["books"]

    policy = apply_policy_v2(
        context["order"],
        context["items"],
        context["payments"],
        context["delivery"],
        context["payment_recon"],
        context["customer"],
        context["order_product"],
    )

    assert policy["primary_issue"] == "valid_split_payment"
    assert policy["secondary_issues"] == ["split_payment"]
    assert policy["recommended_refund_brl"] == 0.0
    assert policy["resolution_actions"] == ["explain_valid_split_payment"]
    assert "verify_payment_allocation" not in policy["resolution_actions"]


def test_verifier_rejects_bad_evidence_format() -> None:
    output = deepcopy(_build_verified_ec004_output())
    output["evidence_ids"][0] = "bad:evidence"

    errors = verify_output(output)

    assert any("invalid format" in error for error in errors)
