from __future__ import annotations

from src.output_builder import OutputBuilder


def test_output_builder_creates_only_source_derived_evidence() -> None:
    facts = {
        "customer": {
            "customer_unique_id": "customer-u",
            "related_order_ids": [],
            "repeat_customer": False,
        },
        "order_product": {
            "order": {"order_id": "order-1"},
            "items": [
                {"order_item_id": "1"},
                {"order_item_id": "2"},
            ],
            "seller_ids": ["seller-1", "seller-2"],
            "product_ids": ["product-1", "product-2"],
            "category_names": ["category-1"],
        },
        "payment": {
            "payments": [{"payment_sequential": "1"}],
            "analysis": {
                "currency": "BRL",
                "item_total_brl": 90.0,
                "freight_total_brl": 10.0,
                "expected_total_brl": 100.0,
                "payment_total_brl": 100.0,
                "difference_brl": 0.0,
                "reconciled": True,
                "payment_types": ["credit_card"],
            },
        },
        "delivery": {
            "analysis": {
                "delivered_at": "2020-01-03 00:00:00",
                "estimated_delivery_at": "2020-01-02 00:00:00",
                "carrier_handoff_at": "2020-01-02 00:00:00",
                "delivery_variance_hours": 24.0,
                "seller_handoff_analysis": [],
                "late_handoff_seller_ids": ["seller-1"],
            }
        },
    }
    decision = {
        "primary_issue": "late_delivery_seller",
        "secondary_issues": ["multi_item_order", "multi_seller_order"],
        "cause_code": "SELLER_HANDOFF_AFTER_LIMIT",
        "responsible_parties": [
            {"party_type": "seller", "party_id": "seller-1"}
        ],
        "recommended_refund_brl": 10.0,
        "resolution_actions": [
            "refund_freight",
            "review_seller_handoff",
            "verify_refund_completion",
            "coordinate_multi_seller_case",
        ],
    }
    output = OutputBuilder().build("EC_999", facts, decision)
    assert output["evidence_ids"] == [
        "order:order-1",
        "item:order-1:1",
        "item:order-1:2",
        "payment:order-1:1",
        "seller:seller-1",
        "policy:SELLER_HANDOFF_AFTER_LIMIT",
    ]
    assert "seller:seller-2" not in output["evidence_ids"]

