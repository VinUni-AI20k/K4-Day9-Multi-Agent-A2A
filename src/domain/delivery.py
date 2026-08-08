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
    raise NotImplementedError("Person B: implement analyze_delivery")
