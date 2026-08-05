"""
Delivery Agent — computes delivery variance and seller handoff analysis.
Input:  order_id, order_data, seller_shipping_limits
Output: delivery timestamps, variance hours, seller handoff analysis
"""

from datetime import datetime
from agents.base_agent import BaseAgent


def _parse_ts(ts_str):
    """Parse a timestamp string; return None if empty/invalid."""
    if not ts_str or ts_str.strip() == "":
        return None
    try:
        return datetime.strptime(ts_str.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _format_ts(ts_str):
    """Return timestamp string in CSV format, or None."""
    if not ts_str or ts_str.strip() == "":
        return None
    return ts_str.strip()


def _hours_diff(dt_a, dt_b):
    """Return (dt_a - dt_b) in hours, rounded to 2 decimals."""
    if dt_a is None or dt_b is None:
        return None
    diff = (dt_a - dt_b).total_seconds() / 3600.0
    return round(diff, 2)


class DeliveryAgent(BaseAgent):
    """Analyses delivery timing and seller handoff compliance."""

    def __init__(self, data_loader):
        super().__init__("delivery_agent", data_loader)

    def process(self, context: dict) -> dict:
        order_id = context["order_id"]
        case_id = context.get("case_id", "")
        order_data = context.get("order_data", {})
        seller_shipping_limits = context.get("seller_shipping_limits", {})

        self.log_action(case_id, "analyze_delivery", {"order_id": order_id})

        # Extract timestamps from order
        delivered_at_str = _format_ts(order_data.get("order_delivered_customer_date", ""))
        estimated_at_str = _format_ts(order_data.get("order_estimated_delivery_date", ""))
        carrier_handoff_str = _format_ts(order_data.get("order_delivered_carrier_date", ""))

        delivered_dt = _parse_ts(delivered_at_str)
        estimated_dt = _parse_ts(estimated_at_str)
        carrier_dt = _parse_ts(carrier_handoff_str)

        # Delivery variance
        delivery_variance_hours = _hours_diff(delivered_dt, estimated_dt)

        # Seller handoff analysis
        seller_handoff_analysis = []
        late_handoff_seller_ids = []

        if carrier_dt is not None:
            for seller_id, limits in seller_shipping_limits.items():
                # Find earliest shipping_limit_date for this seller
                parsed_limits = []
                for lim in limits:
                    parsed = _parse_ts(lim)
                    if parsed:
                        parsed_limits.append((parsed, lim.strip()))
                if not parsed_limits:
                    continue

                # Sort by datetime to find earliest
                parsed_limits.sort(key=lambda x: x[0])
                earliest_dt, earliest_str = parsed_limits[0]

                handoff_variance = _hours_diff(carrier_dt, earliest_dt)
                late_handoff = handoff_variance is not None and handoff_variance > 0

                seller_handoff_analysis.append({
                    "seller_id": seller_id,
                    "shipping_limit_at": earliest_str,
                    "handoff_variance_hours": handoff_variance,
                    "late_handoff": late_handoff,
                })

                if late_handoff:
                    late_handoff_seller_ids.append(seller_id)

        self.log_action(case_id, "delivery_analysis_complete", {
            "delivery_variance_hours": delivery_variance_hours,
            "late_handoff_sellers": late_handoff_seller_ids,
            "handoff_analyses_count": len(seller_handoff_analysis)
        })

        return {
            "delivered_at": delivered_at_str,
            "estimated_delivery_at": estimated_at_str,
            "carrier_handoff_at": carrier_handoff_str,
            "delivery_variance_hours": delivery_variance_hours,
            # README caps seller identifiers at three in submitted arrays.
            "seller_handoff_analysis": seller_handoff_analysis[:3],
            "late_handoff_seller_ids": late_handoff_seller_ids[:3],
        }
