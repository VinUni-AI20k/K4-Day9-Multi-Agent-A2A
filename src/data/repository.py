"""
Data access layer — OWNED BY PERSON A.

Everyone else MUST use OlistRepository (or the Protocol below).
Do NOT read CSV files directly from domain/policy/agent modules.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Protocol

from src.types import CustomerRow, ItemRow, OrderRow, PaymentRow, ProductRow


def _read_csv(path: Path) -> list[dict[str, str]]:
    """Read one Olist CSV while preserving its string-valued row contract."""
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        return [dict(row) for row in csv.DictReader(csv_file)]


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

        orders = _read_csv(self.data_dir / "olist_orders_dataset.csv")
        items = _read_csv(self.data_dir / "olist_order_items_dataset.csv")
        payments = _read_csv(self.data_dir / "olist_order_payments_dataset.csv")
        customers = _read_csv(self.data_dir / "olist_customers_dataset.csv")
        products = _read_csv(self.data_dir / "olist_products_dataset.csv")
        translations = _read_csv(
            self.data_dir / "product_category_name_translation.csv"
        )

        self._orders: dict[str, OrderRow] = {
            row["order_id"]: row for row in orders
        }
        self._customers: dict[str, CustomerRow] = {
            row["customer_id"]: row for row in customers
        }
        self._products: dict[str, ProductRow] = {
            row["product_id"]: row for row in products
        }

        items_by_order: defaultdict[str, list[ItemRow]] = defaultdict(list)
        for row in items:
            items_by_order[row["order_id"]].append(row)
        self._items: dict[str, list[ItemRow]] = {
            order_id: sorted(rows, key=lambda row: int(row["order_item_id"]))
            for order_id, rows in items_by_order.items()
        }

        payments_by_order: defaultdict[str, list[PaymentRow]] = defaultdict(list)
        for row in payments:
            payments_by_order[row["order_id"]].append(row)
        self._payments: dict[str, list[PaymentRow]] = {
            order_id: sorted(
                rows, key=lambda row: int(row["payment_sequential"])
            )
            for order_id, rows in payments_by_order.items()
        }

        orders_by_customer_unique: defaultdict[str, list[str]] = defaultdict(list)
        for order in orders:
            customer = self._customers[order["customer_id"]]
            orders_by_customer_unique[customer["customer_unique_id"]].append(
                order["order_id"]
            )
        self._orders_by_customer_unique: dict[str, list[str]] = {
            customer_unique_id: sorted(order_ids)
            for customer_unique_id, order_ids in orders_by_customer_unique.items()
        }

        self._category_translation: dict[str, str] = {
            row["product_category_name"]: row["product_category_name_english"]
            for row in translations
        }

    def get_order(self, order_id: str) -> OrderRow:
        return self._orders[order_id]

    def get_items(self, order_id: str) -> list[ItemRow]:
        return list(self._items.get(order_id, []))

    def get_payments(self, order_id: str) -> list[PaymentRow]:
        return list(self._payments.get(order_id, []))

    def get_customer(self, customer_id: str) -> CustomerRow:
        return self._customers[customer_id]

    def get_customer_unique_id(self, customer_id: str) -> str:
        return self.get_customer(customer_id)["customer_unique_id"]

    def get_related_order_ids(
        self, customer_unique_id: str, exclude_order_id: str
    ) -> list[str]:
        return [
            order_id
            for order_id in self._orders_by_customer_unique.get(
                customer_unique_id, []
            )
            if order_id != exclude_order_id
        ]

    def get_product(self, product_id: str) -> ProductRow:
        return self._products[product_id]

    def get_category_name(self, product_category_name: str) -> str:
        return self._category_translation.get(
            product_category_name, product_category_name
        )
