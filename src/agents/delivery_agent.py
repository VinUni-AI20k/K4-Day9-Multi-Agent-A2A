"""Delivery timing and seller-handoff specialist."""

from __future__ import annotations

from datetime import datetime

from ..data_repository import OlistRepository
from ..schemas import (
    AgentMessage,
    DeliveryAgentResult,
    hours_between,
    hours_between_datetimes,
    parse_timestamp,
    stable_unique,
)


class DeliveryAgent:
    name = "delivery_agent"

    def investigate(
        self,
        case_id: str,
        order: dict[str, str],
        items: list[dict[str, str]],
        repo: OlistRepository | None = None,
    ) -> AgentMessage:
        carrier_handoff = order["order_delivered_carrier_date"] or None
        order_id = order["order_id"]
        carrier_dt = (
            repo.order_datetime(order_id, "order_delivered_carrier_date")
            if repo
            else parse_timestamp(carrier_handoff)
        )
        limits_by_seller: dict[str, tuple[str, datetime | None]] = {}
        for item in items:
            seller_id = item["seller_id"]
            limit = item["shipping_limit_date"]
            limit_dt = (
                repo.item_datetime(order_id, item["order_item_id"], "shipping_limit_date")
                if repo
                else parse_timestamp(limit)
            )
            if limit and (
                seller_id not in limits_by_seller
                or limit < limits_by_seller[seller_id][0]
            ):
                limits_by_seller[seller_id] = (limit, limit_dt)

        seller_analysis = []
        for seller_id in stable_unique([item["seller_id"] for item in items]):
            limit_pair = limits_by_seller.get(seller_id)
            shipping_limit = limit_pair[0] if limit_pair else None
            variance = hours_between_datetimes(
                carrier_dt, limit_pair[1] if limit_pair else None
            )
            seller_analysis.append(
                {
                    "seller_id": seller_id,
                    "shipping_limit_at": shipping_limit,
                    "handoff_variance_hours": variance,
                    "late_handoff": variance is not None and variance > 0,
                }
            )

        late_sellers = [
            row["seller_id"] for row in seller_analysis if row["late_handoff"]
        ]
        delivered_at = order["order_delivered_customer_date"] or None
        estimated_at = order["order_estimated_delivery_date"] or None
        delivered_dt = (
            repo.order_datetime(order_id, "order_delivered_customer_date")
            if repo
            else parse_timestamp(delivered_at)
        )
        estimated_dt = (
            repo.order_datetime(order_id, "order_estimated_delivery_date")
            if repo
            else parse_timestamp(estimated_at)
        )
        delivery_variance = (
            hours_between_datetimes(delivered_dt, estimated_dt)
            if repo
            else hours_between(delivered_at, estimated_at)
        )
        is_late = bool(delivered_dt and estimated_dt and delivered_dt > estimated_dt)

        result = DeliveryAgentResult(
            analysis={
                "delivered_at": delivered_at,
                "estimated_delivery_at": estimated_at,
                "carrier_handoff_at": carrier_handoff,
                "delivery_variance_hours": delivery_variance,
                "seller_handoff_analysis": seller_analysis,
                "late_handoff_seller_ids": late_sellers,
            },
            is_late=is_late,
        )
        return AgentMessage(
            case_id=case_id,
            sender=self.name,
            recipient="coordinator_agent",
            kind="delivery_analysis",
            payload=result.model_dump(mode="python"),
        )
