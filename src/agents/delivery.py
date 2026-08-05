"""Delivery timing and seller handoff agent (seat M3).

Timestamps are parsed with a strict ``strptime`` format rather than a
format-guessing helper, and the raw CSV string is what gets reported back --
parsing exists only to subtract two moments.

Lateness is strict: a variance of exactly 0 hours is *not* late, for both the
customer delivery and the per-seller carrier handoff.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from src.agents.base import BaseAgent
from src.contracts import DeliveryAnalysis, OrderBundle, SellerHandoff

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Strict parser; returns None for missing or malformed values."""
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip(), TIMESTAMP_FORMAT)
    except ValueError:
        return None


def _variance_hours(later: Optional[datetime], earlier: Optional[datetime]) -> Optional[float]:
    if later is None or earlier is None:
        return None
    return round((later - earlier).total_seconds() / 3600.0, 2)


class DeliveryAgent(BaseAgent):
    name = "delivery_agent"
    default_question = "Tính độ trễ giao hàng và xác định seller bàn giao muộn."

    def compute(self, bundle: OrderBundle) -> DeliveryAnalysis:
        order = bundle.order
        items = bundle.items

        delivered_at = order.order_delivered_customer_date if order else None
        estimated_delivery_at = order.order_estimated_delivery_date if order else None
        carrier_handoff_at = order.order_delivered_carrier_date if order else None

        dt_carrier = parse_timestamp(carrier_handoff_at)
        delivery_variance_hours = _variance_hours(
            parse_timestamp(delivered_at), parse_timestamp(estimated_delivery_at)
        )
        is_late_delivery = delivery_variance_hours is not None and delivery_variance_hours > 0

        seller_handoff_analysis: list[SellerHandoff] = []
        for seller_id in dict.fromkeys(item.seller_id for item in items):
            # Earliest commitment wins: the seller is late once the carrier
            # pickup passes their first shipping_limit_date.
            limits = [
                (parse_timestamp(item.shipping_limit_date), item.shipping_limit_date)
                for item in items
                if item.seller_id == seller_id
            ]
            limits = [(parsed, raw) for parsed, raw in limits if parsed is not None]

            if limits:
                earliest_dt, earliest_raw = min(limits, key=lambda pair: pair[0])
                # Report the untouched CSV string, not a re-formatted one.
                shipping_limit_at: Optional[str] = earliest_raw
                handoff_variance_hours = _variance_hours(dt_carrier, earliest_dt)
            else:
                shipping_limit_at = None
                handoff_variance_hours = None

            seller_handoff_analysis.append(
                SellerHandoff(
                    seller_id=seller_id,
                    shipping_limit_at=shipping_limit_at,
                    handoff_variance_hours=handoff_variance_hours,
                    late_handoff=handoff_variance_hours is not None and handoff_variance_hours > 0,
                )
            )

        return DeliveryAnalysis(
            delivered_at=delivered_at,
            estimated_delivery_at=estimated_delivery_at,
            carrier_handoff_at=carrier_handoff_at,
            delivery_variance_hours=delivery_variance_hours,
            # Uncapped on purpose: the README limit applies to
            # affected_entities.seller_ids, not to this analytical list.
            seller_handoff_analysis=seller_handoff_analysis,
            late_handoff_seller_ids=[s.seller_id for s in seller_handoff_analysis if s.late_handoff],
            is_late_delivery=is_late_delivery,
        )

    def evidence(self, bundle: OrderBundle, facts: DeliveryAnalysis) -> list[str]:
        if not bundle.found:
            return []
        return [f"seller:{seller_id}" for seller_id in facts.late_handoff_seller_ids]

    def review_payload(self, bundle: OrderBundle) -> dict:
        order = bundle.order
        return {
            "order_id": bundle.order_id,
            "order_status": order.order_status if order else None,
            "order_delivered_customer_date": order.order_delivered_customer_date if order else None,
            "order_estimated_delivery_date": order.order_estimated_delivery_date if order else None,
            "order_delivered_carrier_date": order.order_delivered_carrier_date if order else None,
            "shipping_limits": [
                {"seller_id": item.seller_id, "shipping_limit_date": item.shipping_limit_date}
                for item in bundle.items
            ],
        }

    def suggestion(self, facts: DeliveryAnalysis) -> str:
        if facts.is_late_delivery and facts.late_handoff_seller_ids:
            return (
                "Đơn giao trễ và có seller bàn giao sau shipping_limit_date "
                f"({', '.join(facts.late_handoff_seller_ids)}); quy trách nhiệm cho seller."
            )
        if facts.is_late_delivery:
            return "Đơn giao trễ nhưng mọi seller bàn giao đúng hạn; quy trách nhiệm cho đơn vị vận chuyển."
        if facts.delivery_variance_hours is not None:
            return "Đơn giao không muộn hơn ngày dự kiến; không có căn cứ hoàn tiền vì trễ."
        return "Chưa có mốc giao hàng nên không kết luận được trễ hay đúng hạn."

    def clarify(self, bundle: OrderBundle, facts: DeliveryAnalysis, question: str) -> str:
        if facts.is_late_delivery and not facts.late_handoff_seller_ids:
            checked = len(facts.seller_handoff_analysis)
            return (
                f"Đã kiểm tra {checked} seller: mọi shipping_limit_date đều sau hoặc bằng "
                f"carrier_handoff_at={facts.carrier_handoff_at}. Không seller nào trễ, "
                "trách nhiệm thuộc đơn vị vận chuyển."
            )
        if facts.delivered_at is None:
            return (
                f"Xác nhận không có lần giao hàng nào: order_delivered_customer_date là null, "
                f"delivery_variance_hours phải để null."
            )
        return f"Xác nhận delivery_variance_hours={facts.delivery_variance_hours} từ mốc thời gian gốc."
