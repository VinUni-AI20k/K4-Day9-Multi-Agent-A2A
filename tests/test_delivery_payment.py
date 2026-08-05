from src.domain.delivery import analyze_delivery, hours_between, parse_timestamp
from src.domain.payment import reconcile_payment


def test_analyze_delivery_groups_sellers_and_uses_earliest_shipping_limit():
    order = {
        "order_delivered_customer_date": "2018-03-31 15:23:33",
        "order_estimated_delivery_date": "2018-03-28 00:00:00",
        "order_delivered_carrier_date": "2018-03-15 21:33:51",
    }
    items = [
        {"seller_id": "seller-a", "shipping_limit_date": "2018-03-15 20:31:15"},
        {"seller_id": "seller-b", "shipping_limit_date": "2018-03-16 00:00:00"},
        {"seller_id": "seller-a", "shipping_limit_date": "2018-03-16 20:31:15"},
    ]

    result = analyze_delivery(order, items)

    assert result["delivered_at"] == "2018-03-31 15:23:33"
    assert result["delivery_variance_hours"] == 87.39
    assert result["seller_handoff_analysis"] == [
        {
            "seller_id": "seller-a",
            "shipping_limit_at": "2018-03-15 20:31:15",
            "handoff_variance_hours": 1.04,
            "late_handoff": True,
        },
        {
            "seller_id": "seller-b",
            "shipping_limit_at": "2018-03-16 00:00:00",
            "handoff_variance_hours": -2.44,
            "late_handoff": False,
        },
    ]
    assert result["late_handoff_seller_ids"] == ["seller-a"]


def test_analyze_delivery_handles_missing_timestamps_and_no_items():
    result = analyze_delivery(
        {
            "order_delivered_customer_date": "",
            "order_estimated_delivery_date": "",
            "order_delivered_carrier_date": "",
        },
        [],
    )

    assert result == {
        "delivered_at": None,
        "estimated_delivery_at": None,
        "carrier_handoff_at": None,
        "delivery_variance_hours": None,
        "seller_handoff_analysis": [],
        "late_handoff_seller_ids": [],
    }
    assert hours_between(parse_timestamp("2018-01-01 01:30:00"), parse_timestamp("2018-01-01 00:00:00")) == 1.5


def test_reconcile_payment_calculates_rounds_and_keeps_payment_type_order():
    items = [
        {"price": "100.005", "freight_value": "10.004"},
        {"price": "20.00", "freight_value": "1.00"},
    ]
    payments = [
        {"payment_value": "65.50", "payment_type": "credit_card"},
        {"payment_value": "65.51", "payment_type": "voucher"},
        {"payment_value": "0.00", "payment_type": "credit_card"},
    ]

    assert reconcile_payment(items, payments) == {
        "currency": "BRL",
        "item_total_brl": 120.0,
        "freight_total_brl": 11.0,
        "expected_total_brl": 131.0,
        "payment_total_brl": 131.01,
        "difference_brl": 0.01,
        "reconciled": True,
        "payment_types": ["credit_card", "voucher"],
    }


def test_reconcile_payment_without_items_returns_null_reconciliation_values():
    result = reconcile_payment(
        [], [{"payment_value": "12.345", "payment_type": "boleto"}]
    )

    assert result == {
        "currency": "BRL",
        "item_total_brl": None,
        "freight_total_brl": None,
        "expected_total_brl": None,
        "payment_total_brl": 12.35,
        "difference_brl": None,
        "reconciled": None,
        "payment_types": ["boleto"],
    }
