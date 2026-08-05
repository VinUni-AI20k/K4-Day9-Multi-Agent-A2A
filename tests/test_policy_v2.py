from __future__ import annotations

import pytest

from src.policies.ec_policy_v2 import ECPolicyV2


def facts(
    status: str = "delivered",
    payment_count: int = 1,
    is_late: bool = False,
    late_sellers: list[str] | None = None,
    reconciled: bool | None = True,
) -> dict:
    return {
        "customer": {"related_order_ids": [], "repeat_customer": False},
        "order_product": {
            "order": {"order_status": status},
            "items": [{"order_item_id": "1"}],
            "seller_ids": ["seller-1"],
            "category_names": ["category-1"],
            "multiple_categories": False,
        },
        "payment": {
            "payments": [{} for _ in range(payment_count)],
            "analysis": {
                "payment_total_brl": 100.0,
                "freight_total_brl": 10.0,
                "reconciled": reconciled,
            },
        },
        "delivery": {
            "is_late": is_late,
            "analysis": {"late_handoff_seller_ids": late_sellers or []},
        },
    }


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"status": "canceled"}, "canceled_order_paid"),
        ({"status": "unavailable"}, "unavailable_order_paid"),
        ({"is_late": True, "late_sellers": ["seller-1"]}, "late_delivery_seller"),
        ({"is_late": True}, "late_delivery_logistics"),
        ({"payment_count": 2}, "valid_split_payment"),
        ({}, "unsupported_late_claim"),
    ],
)
def test_all_six_primary_issues(kwargs: dict, expected: str) -> None:
    assert ECPolicyV2.evaluate(facts(**kwargs))["primary_issue"] == expected


def test_canceled_paid_has_priority_over_late_and_split_payment() -> None:
    decision = ECPolicyV2.evaluate(
        facts(status="canceled", payment_count=2, is_late=True, late_sellers=["seller-1"])
    )
    assert decision["primary_issue"] == "canceled_order_paid"
    assert decision["responsible_parties"][0]["party_id"] == "OLIST_PLATFORM"
    assert decision["recommended_refund_brl"] == 100.0


def test_secondary_issue_order_is_fixed() -> None:
    assert ECPolicyV2.secondary_issues(2, 2, 2, True, 2) == [
        "multi_item_order",
        "multi_seller_order",
        "split_payment",
        "repeat_customer",
        "multiple_categories",
    ]


def test_late_actions_include_refund_verification_in_business_order() -> None:
    actions = ECPolicyV2.actions(
        "late_delivery_seller", ["multi_seller_order", "split_payment"]
    )
    assert actions == [
        "refund_freight",
        "review_seller_handoff",
        "verify_refund_completion",
        "coordinate_multi_seller_case",
        "verify_payment_allocation",
    ]
    assert len(actions) <= 5


def test_valid_split_payment_has_no_allocation_verification() -> None:
    actions = ECPolicyV2.actions("valid_split_payment", ["split_payment"])
    assert actions == ["explain_valid_split_payment"]


def test_unmatched_facts_raise_instead_of_inventing_taxonomy() -> None:
    with pytest.raises(ValueError, match="do not match"):
        ECPolicyV2.evaluate(facts(reconciled=False))

