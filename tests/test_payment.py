"""
tests/test_payment.py
Unit tests for PaymentAgent (Seat M3).
"""

import pytest
from src.contracts import OrderBundle, PaymentRow, ItemRow, OrderRow
from src.agents.payment import PaymentAgent


def test_payment_agent_reconciled():
    bundle = OrderBundle(
        order_id="EC_001",
        payments=[
            PaymentRow(order_id="EC_001", payment_sequential=1, payment_type="credit_card", payment_installments=1, payment_value=100.0)
        ],
        items=[
            ItemRow(order_id="EC_001", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-01-01 10:00:00", price=80.0, freight_value=20.0)
        ]
    )
    agent = PaymentAgent()
    payload, handoff = agent.run(bundle)

    assert payload.payment_total_brl == 100.0
    assert payload.item_total_brl == 80.0
    assert payload.freight_total_brl == 20.0
    assert payload.expected_total_brl == 100.0
    assert payload.difference_brl == 0.0
    assert payload.reconciled is True
    assert payload.payment_types == ["credit_card"]
    assert payload.payment_ids == ["EC_001:1"]
    assert payload.payment_row_count == 1
    assert handoff.evidence_ids == ["payment:EC_001:1"]


def test_payment_agent_split_payment_order_preserved():
    bundle = OrderBundle(
        order_id="EC_002",
        payments=[
            PaymentRow(order_id="EC_002", payment_sequential=1, payment_type="voucher", payment_installments=1, payment_value=30.0),
            PaymentRow(order_id="EC_002", payment_sequential=2, payment_type="credit_card", payment_installments=2, payment_value=70.0),
            PaymentRow(order_id="EC_002", payment_sequential=3, payment_type="voucher", payment_installments=1, payment_value=10.0),
        ],
        items=[
            ItemRow(order_id="EC_002", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-01-01 10:00:00", price=90.0, freight_value=20.0)
        ]
    )
    agent = PaymentAgent()
    payload, _ = agent.run(bundle)

    assert payload.payment_total_brl == 110.0
    assert payload.expected_total_brl == 110.0
    assert payload.reconciled is True
    assert payload.payment_types == ["voucher", "credit_card"]
    assert payload.payment_row_count == 3


def test_payment_agent_discrepancy_unreconciled():
    bundle = OrderBundle(
        order_id="EC_003",
        payments=[
            PaymentRow(order_id="EC_003", payment_sequential=1, payment_type="boleto", payment_installments=1, payment_value=100.0)
        ],
        items=[
            ItemRow(order_id="EC_003", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-01-01 10:00:00", price=80.0, freight_value=20.20)
        ]
    )
    agent = PaymentAgent()
    payload, handoff = agent.run(bundle)

    assert payload.payment_total_brl == 100.0
    assert payload.expected_total_brl == 100.20
    assert payload.difference_brl == -0.20
    assert payload.reconciled is False
    assert any("vượt ngưỡng 0.10" in msg for msg in handoff.missing_or_conflicting)


def test_payment_agent_tolerance_boundary():
    bundle = OrderBundle(
        order_id="EC_004",
        payments=[
            PaymentRow(order_id="EC_004", payment_sequential=1, payment_type="credit_card", payment_installments=1, payment_value=100.10)
        ],
        items=[
            ItemRow(order_id="EC_004", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-01-01 10:00:00", price=80.0, freight_value=20.0)
        ]
    )
    agent = PaymentAgent()
    payload, _ = agent.run(bundle)

    assert payload.difference_brl == 0.10
    assert payload.reconciled is True


def test_payment_agent_array_truncation_and_real_count():
    payments = [
        PaymentRow(order_id="EC_005", payment_sequential=i, payment_type="credit_card", payment_installments=1, payment_value=10.0)
        for i in range(1, 8)
    ]
    bundle = OrderBundle(order_id="EC_005", payments=payments)
    agent = PaymentAgent()
    payload, handoff = agent.run(bundle)

    assert payload.payment_row_count == 7
    assert len(payload.payment_ids) == 5
    assert payload.payment_ids == ["EC_005:1", "EC_005:2", "EC_005:3", "EC_005:4", "EC_005:5"]
    assert len(handoff.evidence_ids) == 5


def test_payment_agent_no_item_row_null_matrix():
    bundle = OrderBundle(
        order_id="EC_006",
        payments=[
            PaymentRow(order_id="EC_006", payment_sequential=1, payment_type="credit_card", payment_installments=1, payment_value=50.0)
        ],
        items=[]
    )
    agent = PaymentAgent()
    payload, handoff = agent.run(bundle)

    assert payload.payment_total_brl == 50.0
    assert payload.item_total_brl is None
    assert payload.freight_total_brl is None
    assert payload.expected_total_brl is None
    assert payload.difference_brl is None
    assert payload.reconciled is None
    assert payload.payment_row_count == 1
    assert any("no item rows" in msg for msg in handoff.missing_or_conflicting)


def test_payment_agent_rounding_contract():
    bundle = OrderBundle(
        order_id="EC_007",
        payments=[
            PaymentRow(order_id="EC_007", payment_sequential=1, payment_type="credit_card", payment_installments=1, payment_value=10.004),
            PaymentRow(order_id="EC_007", payment_sequential=2, payment_type="credit_card", payment_installments=1, payment_value=10.004),
        ],
        items=[
            ItemRow(order_id="EC_007", order_item_id=1, product_id="P1", seller_id="S1", shipping_limit_date="2023-01-01 10:00:00", price=15.004, freight_value=5.004)
        ]
    )
    agent = PaymentAgent()
    payload, _ = agent.run(bundle)

    assert payload.payment_total_brl == 20.01
    assert payload.item_total_brl == 15.0
    assert payload.freight_total_brl == 5.0
    assert payload.expected_total_brl == 20.0
    assert payload.difference_brl == 0.01
    assert payload.reconciled is True
