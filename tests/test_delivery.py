"""Delivery agent: strict lateness, per-seller handoff, 8-way null matrix."""

from __future__ import annotations

import pytest

from src.agents.delivery import DeliveryAgent, parse_timestamp
from tests.factory import make_bundle, make_item, make_order

AGENT = DeliveryAgent()


def test_parse_timestamp_is_strict():
    assert parse_timestamp("2018-03-10 10:00:00") is not None
    assert parse_timestamp("10/03/2018") is None
    assert parse_timestamp("") is None
    assert parse_timestamp(None) is None


def test_late_delivery_variance():
    bundle = make_bundle(
        order=make_order(
            order_delivered_customer_date="2018-03-31 15:23:33",
            order_estimated_delivery_date="2018-03-28 00:00:00",
        )
    )
    facts = AGENT.compute(bundle)
    assert facts.delivery_variance_hours == 87.39
    assert facts.is_late_delivery is True


def test_exact_zero_variance_is_not_late():
    bundle = make_bundle(
        order=make_order(
            order_delivered_customer_date="2018-03-12 00:00:00",
            order_estimated_delivery_date="2018-03-12 00:00:00",
        )
    )
    facts = AGENT.compute(bundle)
    assert facts.delivery_variance_hours == 0.0
    assert facts.is_late_delivery is False


def test_exact_zero_handoff_variance_is_not_late():
    bundle = make_bundle(
        order=make_order(order_delivered_carrier_date="2018-03-04 10:00:00"),
        items=[make_item(shipping_limit_date="2018-03-04 10:00:00")],
    )
    facts = AGENT.compute(bundle)
    assert facts.seller_handoff_analysis[0].handoff_variance_hours == 0.0
    assert facts.seller_handoff_analysis[0].late_handoff is False
    assert facts.late_handoff_seller_ids == []


def test_earliest_shipping_limit_per_seller_wins():
    bundle = make_bundle(
        order=make_order(order_delivered_carrier_date="2018-03-05 10:00:00"),
        items=[
            make_item(order_item_id=1, shipping_limit_date="2018-03-04 10:00:00"),
            make_item(order_item_id=2, shipping_limit_date="2018-03-06 10:00:00"),
        ],
    )
    facts = AGENT.compute(bundle)
    assert len(facts.seller_handoff_analysis) == 1
    entry = facts.seller_handoff_analysis[0]
    assert entry.shipping_limit_at == "2018-03-04 10:00:00"
    assert entry.handoff_variance_hours == 24.0
    assert entry.late_handoff is True


def test_seller_handoff_analysis_is_not_truncated():
    """affected_entities.seller_ids is capped at 3; this analytical list is not."""
    bundle = make_bundle(
        items=[make_item(order_item_id=i, seller_id=f"s{i}", product_id=f"p{i}") for i in range(1, 6)],
        product_categories={f"p{i}": "cat" for i in range(1, 6)},
    )
    facts = AGENT.compute(bundle)
    assert len(facts.seller_handoff_analysis) == 5


def test_seller_order_follows_item_appearance():
    bundle = make_bundle(
        items=[
            make_item(order_item_id=1, seller_id="sB"),
            make_item(order_item_id=2, seller_id="sA"),
            make_item(order_item_id=3, seller_id="sB"),
        ]
    )
    facts = AGENT.compute(bundle)
    assert [e.seller_id for e in facts.seller_handoff_analysis] == ["sB", "sA"]


@pytest.mark.parametrize(
    "delivered,estimated,carrier,has_items,expect_variance,handoff_is_null",
    [
        ("2018-03-10 10:00:00", "2018-03-12 00:00:00", "2018-03-05 10:00:00", True, -38.0, False),
        (None, "2018-03-12 00:00:00", "2018-03-05 10:00:00", True, None, False),
        ("2018-03-10 10:00:00", None, "2018-03-05 10:00:00", True, None, False),
        ("2018-03-10 10:00:00", "2018-03-12 00:00:00", None, True, -38.0, True),
        (None, None, None, True, None, True),
        ("2018-03-10 10:00:00", "2018-03-12 00:00:00", "2018-03-05 10:00:00", False, -38.0, True),
        (None, "2018-03-12 00:00:00", None, False, None, True),
        (None, None, None, False, None, True),
    ],
)
def test_null_matrix(delivered, estimated, carrier, has_items, expect_variance, handoff_is_null):
    bundle = make_bundle(
        order=make_order(
            order_delivered_customer_date=delivered,
            order_estimated_delivery_date=estimated,
            order_delivered_carrier_date=carrier,
        ),
        items=[make_item()] if has_items else [],
        product_categories={"p1": "cat"} if has_items else {},
    )
    facts = AGENT.compute(bundle)
    assert facts.delivery_variance_hours == expect_variance
    assert facts.is_late_delivery is (expect_variance is not None and expect_variance > 0)

    if not has_items:
        assert facts.seller_handoff_analysis == []
        assert facts.late_handoff_seller_ids == []
    elif handoff_is_null:
        assert facts.seller_handoff_analysis[0].handoff_variance_hours is None
        assert facts.seller_handoff_analysis[0].late_handoff is False


def test_shipping_limit_keeps_the_raw_csv_string():
    bundle = make_bundle(items=[make_item(shipping_limit_date="2018-03-04 10:00:00")])
    facts = AGENT.compute(bundle)
    assert facts.seller_handoff_analysis[0].shipping_limit_at == "2018-03-04 10:00:00"


def test_handoff_carries_case_id():
    _, handoff = AGENT.run(make_bundle(), case_id="EC_042")
    assert handoff.ticket_id == "EC_042"
    assert handoff.from_agent == "delivery_agent"
