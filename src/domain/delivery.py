"""
Delivery domain — OWNED BY PERSON B.

Pure function: no CSV I/O, no file writes, no LLM calls.
"""

from __future__ import annotations

from datetime import datetime

from src.types import DeliveryResult, ItemRow, OrderRow


def parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def hours_between(later: datetime | None, earlier: datetime | None) -> float | None:
    if later is None or earlier is None:
        return None
    return round((later - earlier).total_seconds() / 3600, 2)


def analyze_delivery(order: OrderRow, items: list[ItemRow]) -> DeliveryResult:
    """
    Person B: implement delivery analysis.

    Formulas (README):
      delivery_variance_hours = delivered_customer - estimated_delivery
      handoff_variance_hours  = delivered_carrier - shipping_limit_date (per seller)
      late_handoff = handoff_variance_hours > 0
      late_delivery = delivery_variance_hours > 0

    Edge case — no items:
      seller_handoff_analysis = []
      late_handoff_seller_ids = []
    """
    delivered_at = order.get("order_delivered_customer_date") or None
    estimated_delivery_at = order.get("order_estimated_delivery_date") or None
    carrier_handoff_at = order.get("order_delivered_carrier_date") or None

    delivered_customer = parse_timestamp(delivered_at)
    estimated_delivery = parse_timestamp(estimated_delivery_at)
    carrier_handoff = parse_timestamp(carrier_handoff_at)

    # Preserve seller order from the item rows while retaining the earliest
    # shipping deadline for each seller.
    shipping_limits: dict[str, str | None] = {}
    for item in items:
        seller_id = item["seller_id"]
        shipping_limit_at = item.get("shipping_limit_date") or None
        if seller_id not in shipping_limits:
            shipping_limits[seller_id] = shipping_limit_at
        elif shipping_limit_at is not None:
            current = shipping_limits[seller_id]
            if current is None or shipping_limit_at < current:
                shipping_limits[seller_id] = shipping_limit_at

    seller_handoff_analysis = []
    late_handoff_seller_ids = []
    for seller_id, shipping_limit_at in shipping_limits.items():
        handoff_variance_hours = hours_between(
            carrier_handoff, parse_timestamp(shipping_limit_at)
        )
        late_handoff = (
            handoff_variance_hours is not None and handoff_variance_hours > 0
        )
        seller_handoff_analysis.append(
            {
                "seller_id": seller_id,
                "shipping_limit_at": shipping_limit_at,
                "handoff_variance_hours": handoff_variance_hours,
                "late_handoff": late_handoff,
            }
        )
        if late_handoff:
            late_handoff_seller_ids.append(seller_id)

    return {
        "delivered_at": delivered_at,
        "estimated_delivery_at": estimated_delivery_at,
        "carrier_handoff_at": carrier_handoff_at,
        "delivery_variance_hours": hours_between(
            delivered_customer, estimated_delivery
        ),
        "seller_handoff_analysis": seller_handoff_analysis,
        "late_handoff_seller_ids": late_handoff_seller_ids,
    }
