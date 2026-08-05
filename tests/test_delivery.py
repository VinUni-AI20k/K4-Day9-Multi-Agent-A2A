"""
tests/test_delivery.py
Unit tests for DeliveryAgent (Seat M3).
"""

import pytest
from src.contracts import OrderBundle, OrderRow, ItemRow
from src.agents.delivery import DeliveryAgent, parse_timestamp


def test_parse_timestamp():
    assert parse_timestamp("2023-10-15 14:30:00") is not None
    assert parse_timestamp(None) is None
    assert parse_timestamp("") is None
    assert parse_timestamp("invalid-date") is None


def test_delivery_agent_on_time():
    bundle = OrderBundle(
        order_id="EC_001",
        order=OrderRow(
            order_id="EC_001",
            customer_id="C1",
            order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-05 12:00:00",
            order_estimated_delivery_date="2023-10-06 00:00:00",
        ),
        items=[
            ItemRow(order_id="EC_001", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=50.0, freight_value=10.0)
        ]
    )
    agent = DeliveryAgent()
    payload, handoff = agent.run(bundle)

    assert payload.delivery_variance_hours == -12.0
    assert payload.is_late_delivery is False
    assert payload.seller_handoff_analysis[0].late_handoff is False
    assert payload.late_handoff_seller_ids == []


def test_delivery_agent_late_delivery_carrier_fault():
    bundle = OrderBundle(
        order_id="EC_002",
        order=OrderRow(
            order_id="EC_002",
            customer_id="C2",
            order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-10 12:00:00",
            order_estimated_delivery_date="2023-10-06 12:00:00",
        ),
        items=[
            ItemRow(order_id="EC_002", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=50.0, freight_value=10.0)
        ]
    )
    agent = DeliveryAgent()
    payload, handoff = agent.run(bundle)

    assert payload.delivery_variance_hours == 96.0
    assert payload.is_late_delivery is True
    assert payload.seller_handoff_analysis[0].late_handoff is False
    assert payload.late_handoff_seller_ids == []
    assert "Carrier" in handoff.next_suggestion


def test_delivery_agent_late_delivery_seller_fault():
    bundle = OrderBundle(
        order_id="EC_003",
        order=OrderRow(
            order_id="EC_003",
            customer_id="C3",
            order_status="delivered",
            order_delivered_carrier_date="2023-10-05 10:00:00",
            order_delivered_customer_date="2023-10-08 12:00:00",
            order_estimated_delivery_date="2023-10-06 12:00:00",
        ),
        items=[
            ItemRow(order_id="EC_003", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=50.0, freight_value=10.0)
        ]
    )
    agent = DeliveryAgent()
    payload, handoff = agent.run(bundle)

    assert payload.is_late_delivery is True
    assert payload.seller_handoff_analysis[0].late_handoff is True
    assert payload.seller_handoff_analysis[0].handoff_variance_hours == 48.0
    assert payload.late_handoff_seller_ids == ["S1"]
    assert handoff.evidence_ids == ["seller:S1"]
    assert "Seller" in handoff.next_suggestion


def test_delivery_agent_exact_zero_variance():
    bundle = OrderBundle(
        order_id="EC_004",
        order=OrderRow(
            order_id="EC_004",
            customer_id="C4",
            order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-06 12:00:00",
            order_estimated_delivery_date="2023-10-06 12:00:00",
        ),
        items=[
            ItemRow(order_id="EC_004", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=50.0, freight_value=10.0)
        ]
    )
    agent = DeliveryAgent()
    payload, _ = agent.run(bundle)

    assert payload.delivery_variance_hours == 0.0
    assert payload.is_late_delivery is False


def test_delivery_agent_multiple_sellers_no_truncation():
    items = [
        ItemRow(order_id="EC_005", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-01 10:00:00", price=10.0, freight_value=2.0),
        ItemRow(order_id="EC_005", order_item_id=2, product_id="P2", seller_id="S2", shipping_limit_date="2023-10-01 10:00:00", price=10.0, freight_value=2.0),
        ItemRow(order_id="EC_005", order_item_id=3, product_id="P3", seller_id="S3", shipping_limit_date="2023-10-01 10:00:00", price=10.0, freight_value=2.0),
        ItemRow(order_id="EC_005", order_item_id=4, product_id="P4", seller_id="S4", shipping_limit_date="2023-10-01 10:00:00", price=10.0, freight_value=2.0),
    ]
    bundle = OrderBundle(
        order_id="EC_005",
        order=OrderRow(
            order_id="EC_005",
            customer_id="C5",
            order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-06 12:00:00",
            order_estimated_delivery_date="2023-10-05 12:00:00",
        ),
        items=items
    )
    agent = DeliveryAgent()
    payload, _ = agent.run(bundle)

    assert len(payload.seller_handoff_analysis) == 4
    assert len(payload.late_handoff_seller_ids) == 4
    assert payload.late_handoff_seller_ids == ["S1", "S2", "S3", "S4"]


# C8 - Null Matrix 8 Combinations
def test_null_matrix_comb1_all_present_has_items():
    bundle = OrderBundle(
        order_id="EC_011",
        order=OrderRow(
            order_id="EC_011", customer_id="C", order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-05 10:00:00",
            order_estimated_delivery_date="2023-10-06 10:00:00"
        ),
        items=[ItemRow(order_id="EC_011", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=10.0, freight_value=2.0)]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours == -24.0
    assert payload.is_late_delivery is False
    assert len(payload.seller_handoff_analysis) == 1


def test_null_matrix_comb2_delivered_null_has_items():
    bundle = OrderBundle(
        order_id="EC_012",
        order=OrderRow(
            order_id="EC_012", customer_id="C", order_status="shipped",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date=None,
            order_estimated_delivery_date="2023-10-06 10:00:00"
        ),
        items=[ItemRow(order_id="EC_012", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=10.0, freight_value=2.0)]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours is None
    assert payload.is_late_delivery is False
    assert payload.seller_handoff_analysis[0].late_handoff is False


def test_null_matrix_comb3_estimated_null_has_items():
    bundle = OrderBundle(
        order_id="EC_013",
        order=OrderRow(
            order_id="EC_013", customer_id="C", order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-05 10:00:00",
            order_estimated_delivery_date=None
        ),
        items=[ItemRow(order_id="EC_013", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=10.0, freight_value=2.0)]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours is None
    assert payload.is_late_delivery is False


def test_null_matrix_comb4_carrier_null_has_items():
    bundle = OrderBundle(
        order_id="EC_014",
        order=OrderRow(
            order_id="EC_014", customer_id="C", order_status="delivered",
            order_delivered_carrier_date=None,
            order_delivered_customer_date="2023-10-05 10:00:00",
            order_estimated_delivery_date="2023-10-04 10:00:00"
        ),
        items=[ItemRow(order_id="EC_014", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=10.0, freight_value=2.0)]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours == 24.0
    assert payload.is_late_delivery is True
    assert payload.seller_handoff_analysis[0].handoff_variance_hours is None
    assert payload.seller_handoff_analysis[0].late_handoff is False


def test_null_matrix_comb5_all_dates_null_has_items():
    bundle = OrderBundle(
        order_id="EC_015",
        order=OrderRow(
            order_id="EC_015", customer_id="C", order_status="canceled",
            order_delivered_carrier_date=None,
            order_delivered_customer_date=None,
            order_estimated_delivery_date=None
        ),
        items=[ItemRow(order_id="EC_015", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-10-03 10:00:00", price=10.0, freight_value=2.0)]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours is None
    assert payload.is_late_delivery is False
    assert payload.seller_handoff_analysis[0].handoff_variance_hours is None
    assert payload.seller_handoff_analysis[0].late_handoff is False


def test_null_matrix_comb6_all_dates_present_no_items():
    bundle = OrderBundle(
        order_id="EC_016",
        order=OrderRow(
            order_id="EC_016", customer_id="C", order_status="delivered",
            order_delivered_carrier_date="2023-10-02 10:00:00",
            order_delivered_customer_date="2023-10-05 10:00:00",
            order_estimated_delivery_date="2023-10-04 10:00:00"
        ),
        items=[]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours == 24.0
    assert payload.is_late_delivery is True
    assert payload.seller_handoff_analysis == []
    assert payload.late_handoff_seller_ids == []


def test_null_matrix_comb7_delivered_and_carrier_null_no_items():
    bundle = OrderBundle(
        order_id="EC_017",
        order=OrderRow(
            order_id="EC_017", customer_id="C", order_status="canceled",
            order_delivered_carrier_date=None,
            order_delivered_customer_date=None,
            order_estimated_delivery_date="2023-10-04 10:00:00"
        ),
        items=[]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours is None
    assert payload.is_late_delivery is False
    assert payload.seller_handoff_analysis == []
    assert payload.late_handoff_seller_ids == []


def test_null_matrix_comb8_all_dates_null_no_items():
    bundle = OrderBundle(
        order_id="EC_018",
        order=OrderRow(
            order_id="EC_018", customer_id="C", order_status="unavailable",
            order_delivered_carrier_date=None,
            order_delivered_customer_date=None,
            order_estimated_delivery_date=None
        ),
        items=[]
    )
    payload, _ = DeliveryAgent().run(bundle)
    assert payload.delivery_variance_hours is None
    assert payload.is_late_delivery is False
    assert payload.seller_handoff_analysis == []
    assert payload.late_handoff_seller_ids == []
