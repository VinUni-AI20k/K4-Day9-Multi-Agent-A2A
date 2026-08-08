"""
Order & product domain — OWNED BY PERSON A.

Pure function: no CSV I/O, no file writes, no LLM calls.
"""

from __future__ import annotations

from src.constants import (
    MAX_CATEGORY_NAMES,
    MAX_ITEM_IDS,
    MAX_ORDER_IDS,
    MAX_PRODUCT_IDS,
    MAX_SELLER_IDS,
)
from src.types import ItemRow, OrderProductResult


def build_item_id(order_id: str, order_item_id: str | int) -> str:
    return f"{order_id}:{order_item_id}"


def build_payment_id(order_id: str, payment_sequential: str | int) -> str:
    return f"{order_id}:{payment_sequential}"


def analyze_order_product(
    order_id: str,
    items: list[ItemRow],
    product_ids: list[str],
    category_names: list[str],
) -> OrderProductResult:
    """
    Person A: implement aggregation from items + product lookups.

    Rules:
    - item_ids: f"{order_id}:{order_item_id}" in order_item_id order
    - seller_ids: unique, stable order = first appearance in items
    - product_ids / category_names: stable source order from items
    - Cap arrays per constants (MAX_*)
    - affected_entities.order_ids contains ONLY the claimed order
    """
    raise NotImplementedError("Person A: implement analyze_order_product")
