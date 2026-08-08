"""
Customer domain — OWNED BY PERSON A.

Pure function: no CSV I/O, no file writes, no LLM calls.
"""

from __future__ import annotations

from src.constants import MAX_RELATED_ORDER_IDS
from src.types import CustomerResult


def analyze_customer(
    customer_unique_id: str | None,
    related_order_ids: list[str],
    include_history: bool,
) -> CustomerResult:
    """
    Build CustomerResult.

    - If include_history is False: related_order_ids must be [].
    - Cap related_order_ids at MAX_RELATED_ORDER_IDS (already sorted by repo).
    """
    if not include_history:
        return CustomerResult(
            customer_unique_id=customer_unique_id,
            related_order_ids=[],
        )
    return CustomerResult(
        customer_unique_id=customer_unique_id,
        related_order_ids=related_order_ids[:MAX_RELATED_ORDER_IDS],
    )
