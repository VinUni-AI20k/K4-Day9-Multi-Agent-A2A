from __future__ import annotations

import pytest

from src.agents.delivery_agent import DeliveryAgent
from tests._support import get_repo


def order(delivered: str | None, estimated: str | None, carrier: str | None) -> dict[str, str]:
    return {
        "order_id": "order",
        "order_delivered_customer_date": delivered or "",
        "order_estimated_delivery_date": estimated or "",
        "order_delivered_carrier_date": carrier or "",
    }


def item(item_id: str, seller: str, limit: str) -> dict[str, str]:
    return {
        "order_id": "order",
        "order_item_id": item_id,
        "seller_id": seller,
        "shipping_limit_date": limit,
    }


@pytest.mark.parametrize(
    ("delivered", "expected", "variance", "is_late"),
    [
        ("2020-01-01 00:00:00", "2020-01-02 00:00:00", -24.0, False),
        ("2020-01-02 00:00:00", "2020-01-02 00:00:00", 0.0, False),
        ("2020-01-03 12:00:00", "2020-01-02 00:00:00", 36.0, True),
    ],
)
def test_delivery_early_on_time_and_late(
    delivered: str, expected: str, variance: float, is_late: bool
) -> None:
    payload = DeliveryAgent().investigate(
        "EC_999", order(delivered, expected, "2020-01-01 00:00:00"), []
    ).payload
    assert payload["analysis"]["delivery_variance_hours"] == variance
    assert payload["is_late"] is is_late


def test_multi_seller_uses_each_sellers_earliest_limit() -> None:
    items = [
        item("1", "seller-a", "2020-01-02 00:00:00"),
        item("2", "seller-a", "2020-01-03 00:00:00"),
        item("3", "seller-b", "2020-01-05 00:00:00"),
    ]
    analysis = DeliveryAgent().investigate(
        "EC_999",
        order("2020-01-08 00:00:00", "2020-01-07 00:00:00", "2020-01-04 00:00:00"),
        items,
    ).payload["analysis"]
    assert analysis["seller_handoff_analysis"][0]["handoff_variance_hours"] == 48.0
    assert analysis["seller_handoff_analysis"][1]["handoff_variance_hours"] == -24.0
    assert analysis["late_handoff_seller_ids"] == ["seller-a"]


def test_missing_timestamps_and_no_items_return_null_and_empty_arrays() -> None:
    analysis = DeliveryAgent().investigate(
        "EC_999", order(None, None, None), []
    ).payload["analysis"]
    assert analysis["delivery_variance_hours"] is None
    assert analysis["seller_handoff_analysis"] == []
    assert analysis["late_handoff_seller_ids"] == []


def test_real_case_uses_repository_normalized_datetimes() -> None:
    repo = get_repo()
    order_id = "eb09635680fadffb33358e40b05c9029"
    payload = DeliveryAgent().investigate(
        "EC_002", repo.order(order_id), repo.items(order_id), repo
    ).payload
    assert payload["analysis"]["delivery_variance_hours"] == 87.39
    assert payload["analysis"]["seller_handoff_analysis"][0][
        "handoff_variance_hours"
    ] == 1.04

