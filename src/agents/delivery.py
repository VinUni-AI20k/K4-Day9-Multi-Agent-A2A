"""
src/agents/delivery.py
Delivery Agent implementation for Seat M3.
"""

from typing import Tuple, List, Optional
from datetime import datetime
from src.contracts import OrderBundle, DeliveryAnalysis, SellerHandoff, Handoff
from src.agents.base import BaseAgent


def parse_timestamp(s: Optional[str]) -> Optional[datetime]:
    """
    Parses a timestamp string in "%Y-%m-%d %H:%M:%S" format.
    Returns None if s is None, empty, or invalid.
    """
    if not s or not isinstance(s, str):
        return None
    try:
        return datetime.strptime(s.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


class DeliveryAgent(BaseAgent):
    def __init__(self, agent_name: str = "delivery_agent"):
        super().__init__(agent_name)

    def analyze(self, bundle: OrderBundle) -> DeliveryAnalysis:
        """
        Calculates DeliveryAnalysis based on OrderBundle.
        Strict timestamp parsing using datetime.strptime("%Y-%m-%d %H:%M:%S").
        Strict late policy: variance > 0 (0.0 hours variance is NOT late).
        """
        order = bundle.order
        items = bundle.items or []

        delivered_at = order.order_delivered_customer_date if order else None
        estimated_delivery_at = order.order_estimated_delivery_date if order else None
        carrier_handoff_at = order.order_delivered_carrier_date if order else None

        dt_delivered = parse_timestamp(delivered_at)
        dt_estimated = parse_timestamp(estimated_delivery_at)
        dt_carrier = parse_timestamp(carrier_handoff_at)

        if dt_delivered is not None and dt_estimated is not None:
            variance_sec = (dt_delivered - dt_estimated).total_seconds()
            delivery_variance_hours: Optional[float] = round(variance_sec / 3600.0, 2)
        else:
            delivery_variance_hours = None

        is_late_delivery = (
            delivery_variance_hours is not None and delivery_variance_hours > 0
        )

        # Per-seller handoff analysis
        seller_handoff_analysis: List[SellerHandoff] = []
        if items:
            # Preserve order of seller appearance in items
            seller_ids = list(dict.fromkeys(it.seller_id for it in items if it.seller_id))

            for sid in seller_ids:
                seller_items = [it for it in items if it.seller_id == sid]
                # Parse all valid shipping_limit_date for this seller
                parsed_limits = []
                for it in seller_items:
                    dt_lim = parse_timestamp(it.shipping_limit_date)
                    if dt_lim is not None:
                        parsed_limits.append(dt_lim)

                if parsed_limits:
                    earliest_limit_dt = min(parsed_limits)
                    shipping_limit_at: Optional[str] = earliest_limit_dt.strftime("%Y-%m-%d %H:%M:%S")

                    if dt_carrier is not None:
                        hv_sec = (dt_carrier - earliest_limit_dt).total_seconds()
                        handoff_variance_hours: Optional[float] = round(hv_sec / 3600.0, 2)
                    else:
                        handoff_variance_hours = None
                else:
                    shipping_limit_at = None
                    handoff_variance_hours = None

                late_handoff = (
                    handoff_variance_hours is not None and handoff_variance_hours > 0
                )

                seller_handoff_analysis.append(
                    SellerHandoff(
                        seller_id=sid,
                        shipping_limit_at=shipping_limit_at,
                        handoff_variance_hours=handoff_variance_hours,
                        late_handoff=late_handoff,
                    )
                )

        late_handoff_seller_ids = [
            sh.seller_id for sh in seller_handoff_analysis if sh.late_handoff
        ]

        return DeliveryAnalysis(
            delivered_at=delivered_at,
            estimated_delivery_at=estimated_delivery_at,
            carrier_handoff_at=carrier_handoff_at,
            delivery_variance_hours=delivery_variance_hours,
            seller_handoff_analysis=seller_handoff_analysis,
            late_handoff_seller_ids=late_handoff_seller_ids,
            is_late_delivery=is_late_delivery,
        )

    def run(self, bundle: OrderBundle, question: str = "") -> Tuple[DeliveryAnalysis, Handoff]:
        payload = self.analyze(bundle)

        evidence_ids = [f"seller:{sid}" for sid in payload.late_handoff_seller_ids]

        missing_or_conflicting: List[str] = []
        if payload.delivered_at is None:
            missing_or_conflicting.append("Thiếu ngày giao hàng cho khách (delivered_customer_date is null)")
        if payload.estimated_delivery_at is None:
            missing_or_conflicting.append("Thiếu ngày giao hàng dự kiến (estimated_delivery_date is null)")
        if payload.carrier_handoff_at is None:
            missing_or_conflicting.append("Thiếu ngày bàn giao đơn vị vận chuyển (delivered_carrier_date is null)")

        if payload.is_late_delivery:
            if payload.late_handoff_seller_ids:
                next_suggestion = f"Đơn trễ do Seller bàn giao muộn ({', '.join(payload.late_handoff_seller_ids)})"
            else:
                next_suggestion = "Đơn trễ do đơn vị vận chuyển (Carrier)"
        else:
            if payload.delivery_variance_hours is not None:
                next_suggestion = "Giao hàng đúng hạn"
            else:
                next_suggestion = "Chưa thể kết luận trễ/đúng hạn do thiếu mốc thời gian"

        handoff = Handoff(
            ticket_id=bundle.order_id,
            from_agent=self.agent_name,
            to_agent="policy_agent",
            question=question or "Kiểm tra tình trạng giao hàng và trách nhiệm trễ đơn",
            facts=payload.model_dump(),
            evidence_ids=evidence_ids,
            missing_or_conflicting=missing_or_conflicting,
            next_suggestion=next_suggestion,
        )

        return payload, handoff
