"""
Data access layer — OWNED BY PERSON A.

Everyone else MUST use OlistRepository (or the Protocol below).
Do NOT read CSV files directly from domain/policy/agent modules.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from src.types import CustomerRow, ItemRow, OrderRow, PaymentRow, ProductRow


class OlistRepositoryProtocol(Protocol):
    """Contract — implement all methods with these signatures."""

    def get_order(self, order_id: str) -> OrderRow:
        """Return order row. Raise KeyError if not found."""
        ...

    def get_items(self, order_id: str) -> list[ItemRow]:
        """Return item rows sorted by int(order_item_id)."""
        ...

    def get_payments(self, order_id: str) -> list[PaymentRow]:
        """Return payment rows sorted by int(payment_sequential)."""
        ...

    def get_customer(self, customer_id: str) -> CustomerRow:
        """Return customer row. Raise KeyError if not found."""
        ...

    def get_customer_unique_id(self, customer_id: str) -> str:
        """Shortcut for customers[customer_id]['customer_unique_id']."""
        ...

    def get_related_order_ids(
        self, customer_unique_id: str, exclude_order_id: str
    ) -> list[str]:
        """
        Other orders for same customer_unique_id, excluding claimed order.
        Stable sort by order_id ascending. Cap not applied here (builder caps).
        """
        ...

    def get_product(self, product_id: str) -> ProductRow:
        """Return product row. Raise KeyError if not found."""
        ...

    def get_category_name(self, product_category_name: str) -> str:
        """
        Return English category name from translation table.
        Fallback to raw product_category_name if no translation.
        """
        ...


class OlistRepository:
    """
    CSV-backed repository. Person A: implement __init__ and all methods.

    Suggested indexing in __init__:
      - orders by order_id
      - items by order_id (list)
      - payments by order_id (list)
      - customers by customer_id
      - products by product_id
      - customer_unique_id -> list[order_id]
      - category translation dict
    """

    def __init__(self, data_dir: Path | str) -> None:
        self.data_dir = Path(data_dir)
        raise NotImplementedError(
            "Person A: implement OlistRepository.__init__ — load & index CSVs"
        )

    def get_order(self, order_id: str) -> OrderRow:
        raise NotImplementedError

    def get_items(self, order_id: str) -> list[ItemRow]:
        raise NotImplementedError

    def get_payments(self, order_id: str) -> list[PaymentRow]:
        raise NotImplementedError

    def get_customer(self, customer_id: str) -> CustomerRow:
        raise NotImplementedError

    def get_customer_unique_id(self, customer_id: str) -> str:
        raise NotImplementedError

    def get_related_order_ids(
        self, customer_unique_id: str, exclude_order_id: str
    ) -> list[str]:
        raise NotImplementedError

    def get_product(self, product_id: str) -> ProductRow:
        raise NotImplementedError

    def get_category_name(self, product_category_name: str) -> str:
        raise NotImplementedError
