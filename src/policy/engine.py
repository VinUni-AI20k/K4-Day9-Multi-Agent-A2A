"""
Policy engine — OWNED BY PERSON C.

Pure function: applies EC_POLICY_V2 in priority order.
"""

from __future__ import annotations

from src.types import (
    CustomerResult,
    DeliveryResult,
    ItemRow,
    OrderProductResult,
    OrderRow,
    PaymentResult,
    PaymentRow,
    PolicyResult,
)


def apply_policy_v2(
    order: OrderRow,
    items: list[ItemRow],
    payments: list[PaymentRow],
    delivery: DeliveryResult,
    payment_recon: PaymentResult,
    customer: CustomerResult,
    order_product: OrderProductResult,
) -> PolicyResult:
    """
    Person C: implement full EC_POLICY_V2.

    See src/constants.py for primary/secondary order and mappings.
    See TEAM_GUIDE.md section "Person C" for action/evidence rules.
    """
    raise NotImplementedError("Person C: implement apply_policy_v2")
