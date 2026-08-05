"""Read-only indexed access to the Olist CSV files."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

import pandas as pd

from .config import CSV_FILES
from .schemas import InvestigationError, parse_timestamp


class OlistRepository:
    """Loads source rows once and exposes domain-scoped lookup methods."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self._orders_in_source_order = self._read(CSV_FILES["orders"])
        self._customers = self._index_unique(
            self._read(CSV_FILES["customers"]), "customer_id"
        )
        self._orders = self._index_unique(self._orders_in_source_order, "order_id")
        self._items = self._group(self._read(CSV_FILES["items"]), "order_id")
        self._payments = self._group(
            self._read(CSV_FILES["payments"]), "order_id"
        )
        self._products = self._index_unique(
            self._read(CSV_FILES["products"]), "product_id"
        )
        self._sellers = self._index_unique(
            self._read(CSV_FILES["sellers"]), "seller_id"
        )
        self._order_datetimes = self._normalize_order_datetimes()
        self._item_datetimes = self._normalize_item_datetimes()
        self._order_ids_by_unique_customer = self._build_customer_history()

    def _read(self, filename: str) -> list[dict[str, str]]:
        path = self.data_dir / filename
        if not path.is_file():
            raise InvestigationError(f"Missing source file: {path}")
        frame = pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            encoding="utf-8-sig",
        )
        return frame.to_dict(orient="records")

    def _normalize_order_datetimes(self) -> dict[str, dict[str, datetime | None]]:
        columns = (
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        )
        return {
            row["order_id"]: {
                column: parse_timestamp(row[column] or None)
                for column in columns
            }
            for row in self._orders_in_source_order
        }

    def _normalize_item_datetimes(
        self,
    ) -> dict[tuple[str, str], dict[str, datetime | None]]:
        rows = [item for order_items in self._items.values() for item in order_items]
        return {
            (row["order_id"], row["order_item_id"]): {
                "shipping_limit_date": parse_timestamp(
                    row["shipping_limit_date"] or None
                )
            }
            for row in rows
        }

    @staticmethod
    def _index_unique(
        rows: Iterable[dict[str, str]], key: str
    ) -> dict[str, dict[str, str]]:
        return {row[key]: row for row in rows}

    @staticmethod
    def _group(
        rows: Iterable[dict[str, str]], key: str
    ) -> dict[str, list[dict[str, str]]]:
        grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in rows:
            grouped[row[key]].append(row)
        return dict(grouped)

    def _build_customer_history(self) -> dict[str, list[str]]:
        result: dict[str, list[str]] = defaultdict(list)
        for order in self._orders_in_source_order:
            customer = self._customers.get(order["customer_id"])
            if customer:
                result[customer["customer_unique_id"]].append(order["order_id"])
        return dict(result)

    def order(self, order_id: str) -> dict[str, str]:
        try:
            return self._orders[order_id]
        except KeyError as exc:
            raise InvestigationError(f"Unknown claimed_order_id: {order_id}") from exc

    def customer(self, customer_id: str) -> dict[str, str]:
        try:
            return self._customers[customer_id]
        except KeyError as exc:
            raise InvestigationError(f"Unknown customer_id: {customer_id}") from exc

    def customer_order_ids(self, customer_unique_id: str) -> list[str]:
        return list(self._order_ids_by_unique_customer.get(customer_unique_id, []))

    def items(self, order_id: str) -> list[dict[str, str]]:
        return list(self._items.get(order_id, []))

    def payments(self, order_id: str) -> list[dict[str, str]]:
        return list(self._payments.get(order_id, []))

    def product(self, product_id: str) -> dict[str, str] | None:
        return self._products.get(product_id)

    def has_seller(self, seller_id: str) -> bool:
        return seller_id in self._sellers

    # Public API names used by agents, scripts, and tests.
    def get_order(self, order_id: str) -> dict[str, str]:
        return self.order(order_id)

    def get_order_items(self, order_id: str) -> list[dict[str, str]]:
        return self.items(order_id)

    def get_order_payments(self, order_id: str) -> list[dict[str, str]]:
        return self.payments(order_id)

    def get_customer(self, customer_id: str) -> dict[str, str]:
        return self.customer(customer_id)

    def get_customer_orders(self, customer_unique_id: str) -> list[str]:
        return self.customer_order_ids(customer_unique_id)

    def get_products(self, product_ids: list[str]) -> list[dict[str, str]]:
        return [self._products[value] for value in product_ids if value in self._products]

    def get_sellers(self, seller_ids: list[str]) -> list[dict[str, str]]:
        return [self._sellers[value] for value in seller_ids if value in self._sellers]

    def order_exists(self, order_id: str) -> bool:
        return order_id in self._orders

    def order_datetime(self, order_id: str, column: str) -> datetime | None:
        return self._order_datetimes[order_id][column]

    def item_datetime(
        self, order_id: str, order_item_id: str, column: str
    ) -> datetime | None:
        return self._item_datetimes[(order_id, order_item_id)][column]
