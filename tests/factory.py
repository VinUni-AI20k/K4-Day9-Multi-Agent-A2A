"""Fixture builders shared by every seat.

Contract models forbid extra keys and require every field, so tests must never
construct them positionally.  Going through these helpers means a future
contract change is absorbed in one file instead of across every test module.
"""

from __future__ import annotations

from typing import Any

from src.contracts import (
    CustomerContext,
    DeliveryAnalysis,
    ItemRow,
    OrderBundle,
    OrderFacts,
    OrderRow,
    PaymentReconciliation,
    PaymentRow,
    SellerHandoff,
)

DEFAULT_ORDER_ID = "o1"


def make_order(**overrides: Any) -> OrderRow:
    base = dict(
        order_id=DEFAULT_ORDER_ID,
        customer_id="c1",
        order_status="delivered",
        order_purchase_timestamp="2018-03-01 10:00:00",
        order_approved_at="2018-03-01 11:00:00",
        order_delivered_carrier_date="2018-03-05 10:00:00",
        order_delivered_customer_date="2018-03-10 10:00:00",
        order_estimated_delivery_date="2018-03-12 00:00:00",
    )
    return OrderRow(**{**base, **overrides})


def make_item(**overrides: Any) -> ItemRow:
    base = dict(
        order_id=DEFAULT_ORDER_ID,
        order_item_id=1,
        product_id="p1",
        seller_id="s1",
        shipping_limit_date="2018-03-04 10:00:00",
        price=80.0,
        freight_value=20.0,
    )
    return ItemRow(**{**base, **overrides})


def make_payment(**overrides: Any) -> PaymentRow:
    base = dict(
        order_id=DEFAULT_ORDER_ID,
        payment_sequential=1,
        payment_type="credit_card",
        payment_installments=1,
        payment_value=100.0,
    )
    return PaymentRow(**{**base, **overrides})


def make_bundle(**overrides: Any) -> OrderBundle:
    """Build a complete OrderBundle; pass only what the test cares about."""
    items = overrides.pop("items", None)
    if items is None:
        items = [make_item()]
    payments = overrides.pop("payments", None)
    if payments is None:
        payments = [make_payment()]

    order = overrides.pop("order", "__default__")
    if order == "__default__":
        order = make_order()

    categories = overrides.pop("product_categories", None)
    if categories is None:
        categories = {item.product_id: "cat_" + item.product_id for item in items}

    base = dict(
        order_id=DEFAULT_ORDER_ID,
        found=True,
        order=order,
        customer_id="c1",
        customer_unique_id="u1",
        items=items,
        payments=payments,
        product_categories=categories,
        sibling_order_ids=[],
    )
    return OrderBundle(**{**base, **overrides})


def make_customer_context(**overrides: Any) -> CustomerContext:
    base = dict(customer_unique_id="u1", related_order_ids=[], is_repeat_customer=False)
    return CustomerContext(**{**base, **overrides})


def make_order_facts(**overrides: Any) -> OrderFacts:
    base = dict(
        order_status="delivered",
        item_ids=["o1:1"],
        seller_ids=["s1"],
        product_ids=["p1"],
        category_names=["cat_p1"],
        item_count=1,
        seller_count=1,
        category_count=1,
        item_total_brl=80.0,
        freight_total_brl=20.0,
    )
    return OrderFacts(**{**base, **overrides})


def make_payment_recon(**overrides: Any) -> PaymentReconciliation:
    base = dict(
        currency="BRL",
        item_total_brl=80.0,
        freight_total_brl=20.0,
        expected_total_brl=100.0,
        payment_total_brl=100.0,
        difference_brl=0.0,
        reconciled=True,
        payment_types=["credit_card"],
        payment_ids=["o1:1"],
        payment_row_count=1,
    )
    return PaymentReconciliation(**{**base, **overrides})


def make_delivery(**overrides: Any) -> DeliveryAnalysis:
    base = dict(
        delivered_at="2018-03-10 10:00:00",
        estimated_delivery_at="2018-03-12 00:00:00",
        carrier_handoff_at="2018-03-05 10:00:00",
        delivery_variance_hours=-38.0,
        seller_handoff_analysis=[],
        late_handoff_seller_ids=[],
        is_late_delivery=False,
    )
    return DeliveryAnalysis(**{**base, **overrides})


def make_seller_handoff(**overrides: Any) -> SellerHandoff:
    base = dict(
        seller_id="s1",
        shipping_limit_at="2018-03-04 10:00:00",
        handoff_variance_hours=24.0,
        late_handoff=True,
    )
    return SellerHandoff(**{**base, **overrides})
