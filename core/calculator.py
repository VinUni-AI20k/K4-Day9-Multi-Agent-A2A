"""
core/calculator.py
------------------
All numerical calculations for the dispute resolution system.

NO LLM — deterministic Python only.
Results rounded to 2 decimal places as required by EC_POLICY_V2.
"""

import math
from datetime import datetime


# ------------------------------------------------------------------
# Timestamp helpers
# ------------------------------------------------------------------

TS_FMT = "%Y-%m-%d %H:%M:%S"


def _parse(ts) -> datetime | None:
    """Parse a timestamp string to datetime. Returns None if invalid/missing."""
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts
    if isinstance(ts, float) and math.isnan(ts):
        return None
    ts_str = str(ts).strip()
    if ts_str.lower() in ("nan", "none", "nat", ""):
        return None
    try:
        return datetime.strptime(ts_str, TS_FMT)
    except ValueError:
        # Try with just date
        try:
            return datetime.strptime(ts_str[:19], TS_FMT)
        except ValueError:
            return None


def _fmt(ts_str: str | None) -> str | None:
    """Return timestamp string exactly as stored in CSV, or None."""
    if ts_str is None:
        return None
    s = str(ts_str).strip()
    if s.lower() in ("nan", "none", "nat", ""):
        return None
    return s


def _hours_diff(t1: datetime | None, t2: datetime | None) -> float | None:
    """Compute (t1 - t2) in hours, rounded 2dp. Returns None if either is None."""
    if t1 is None or t2 is None:
        return None
    return round((t1 - t2).total_seconds() / 3600.0, 2)


# ------------------------------------------------------------------
# Delivery Analysis
# ------------------------------------------------------------------

def calculate_delivery(order: dict, items: list[dict]) -> dict:
    """
    Computes:
      - delivery_variance_hours  = delivered_customer - estimated_delivery
      - per-seller handoff_variance_hours = delivered_carrier - seller.min(shipping_limit_date)
      - late_handoff_seller_ids
    """
    delivered_at_str = _fmt(order.get("order_delivered_customer_date"))
    estimated_at_str = _fmt(order.get("order_estimated_delivery_date"))
    carrier_at_str   = _fmt(order.get("order_delivered_carrier_date"))

    delivered_dt  = _parse(delivered_at_str)
    estimated_dt  = _parse(estimated_at_str)
    carrier_dt    = _parse(carrier_at_str)

    delivery_variance_hours = _hours_diff(delivered_dt, estimated_dt)

    # --- Per-seller handoff analysis ---
    # Group items by seller → find min(shipping_limit_date) per seller
    seller_min_limit: dict[str, datetime | None] = {}
    seller_limit_str: dict[str, str | None] = {}

    for item in items:
        sid = item.get("seller_id", "")
        limit_str = _fmt(item.get("shipping_limit_date"))
        limit_dt  = _parse(limit_str)
        if sid not in seller_min_limit:
            seller_min_limit[sid] = limit_dt
            seller_limit_str[sid] = limit_str
        else:
            # Keep earliest limit for this seller
            if limit_dt is not None and (
                seller_min_limit[sid] is None or limit_dt < seller_min_limit[sid]
            ):
                seller_min_limit[sid] = limit_dt
                seller_limit_str[sid] = limit_str

    seller_handoff_analysis: list[dict] = []
    late_handoff_seller_ids: list[str] = []

    for sid, min_limit_dt in seller_min_limit.items():
        hv = _hours_diff(carrier_dt, min_limit_dt)
        late = (hv is not None and hv > 0)
        seller_handoff_analysis.append(
            {
                "seller_id": sid,
                "shipping_limit_at": seller_limit_str[sid],
                "handoff_variance_hours": hv,
                "late_handoff": late,
            }
        )
        if late and sid not in late_handoff_seller_ids:
            late_handoff_seller_ids.append(sid)

    return {
        "delivered_at": delivered_at_str,
        "estimated_delivery_at": estimated_at_str,
        "carrier_handoff_at": carrier_at_str,
        "delivery_variance_hours": delivery_variance_hours,
        "seller_handoff_analysis": seller_handoff_analysis,
        "late_handoff_seller_ids": late_handoff_seller_ids,
    }


# ------------------------------------------------------------------
# Payment Reconciliation
# ------------------------------------------------------------------

def _safe_float(val) -> float:
    """Convert str/float to float safely."""
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def calculate_payment(items: list[dict], payments: list[dict]) -> dict:
    """
    Computes item_total, freight_total, expected_total, payment_total,
    difference_brl, reconciled.

    If no items exist → expected_total, difference_brl, reconciled = null.
    """
    payment_types = list(dict.fromkeys(p.get("payment_type", "") for p in payments))
    payment_total = round(sum(_safe_float(p.get("payment_value", 0)) for p in payments), 2)

    if not items:
        return {
            "currency": "BRL",
            "item_total_brl": None,
            "freight_total_brl": None,
            "expected_total_brl": None,
            "payment_total_brl": payment_total,
            "difference_brl": None,
            "reconciled": None,
            "payment_types": payment_types,
        }

    item_total    = round(sum(_safe_float(i.get("price", 0))         for i in items), 2)
    freight_total = round(sum(_safe_float(i.get("freight_value", 0)) for i in items), 2)
    expected_total = round(item_total + freight_total, 2)
    difference     = round(payment_total - expected_total, 2)
    reconciled     = abs(difference) <= 0.10

    return {
        "currency": "BRL",
        "item_total_brl": item_total,
        "freight_total_brl": freight_total,
        "expected_total_brl": expected_total,
        "payment_total_brl": payment_total,
        "difference_brl": difference,
        "reconciled": reconciled,
        "payment_types": payment_types,
    }
