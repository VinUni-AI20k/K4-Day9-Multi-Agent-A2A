"""CSV ingestion and join layer.

Everything is loaded once into plain dict indexes.  Per-case lookups are O(1);
a naive ``df[df.col == x]`` scan would re-walk 100k rows for every one of the
~300 lookups this run performs.

Timestamps are kept as the exact strings found in the CSV -- the output schema
requires the source formatting, so nothing is ever parsed and re-formatted here.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from src.config import CSV_FILES, DATA_DIR, FLAGS
from src.contracts import ItemRow, OrderBundle, OrderRow, PaymentRow


def _rows(path: Path, encoding: str = "utf-8-sig") -> Iterator[dict[str, str]]:
    """Stream a CSV as dicts of raw strings (no pandas type coercion)."""
    with path.open("r", encoding=encoding, newline="") as fh:
        for row in csv.DictReader(fh):
            yield {(k or "").strip(): (v if v is not None else "") for k, v in row.items()}


def _clean(value: str | None) -> str | None:
    """Empty / NaN-ish cells become None so Pydantic optional fields accept them."""
    if value is None:
        return None
    text = value.strip()
    if not text or text.lower() in {"nan", "null", "none"}:
        return None
    return text


def _num(value: str | None, default: float = 0.0) -> float:
    cleaned = _clean(value)
    if cleaned is None:
        return default
    try:
        return float(cleaned)
    except ValueError:
        return default


def _int(value: str | None, default: int = 0) -> int:
    cleaned = _clean(value)
    if cleaned is None:
        return default
    try:
        return int(float(cleaned))
    except ValueError:
        return default


class DataStore:
    """Immutable, fully indexed view over the Olist tables this lab needs."""

    def __init__(self, data_dir: Path | str = DATA_DIR) -> None:
        self.data_dir = Path(data_dir)
        self.orders: dict[str, OrderRow] = {}
        self.order_purchase: dict[str, str] = {}
        self.customer_unique: dict[str, str] = {}
        self.items: dict[str, list[ItemRow]] = {}
        self.payments: dict[str, list[PaymentRow]] = {}
        self.product_category: dict[str, str | None] = {}
        self.category_en: dict[str, str] = {}
        self.orders_by_customer_unique: dict[str, list[str]] = {}
        self.seller_ids: set[str] = set()
        self._load()

    # -- loading ----------------------------------------------------------
    def _load(self) -> None:
        self._load_orders()
        self._load_customers()
        self._load_items()
        self._load_payments()
        self._load_products()
        self._index_customer_orders()

    def _load_orders(self) -> None:
        for row in _rows(self.data_dir / CSV_FILES["orders"]):
            order_id = _clean(row.get("order_id"))
            customer_id = _clean(row.get("customer_id"))
            if not order_id or not customer_id:
                continue
            purchase = _clean(row.get("order_purchase_timestamp"))
            self.orders[order_id] = OrderRow(
                order_id=order_id,
                customer_id=customer_id,
                order_status=_clean(row.get("order_status")) or "unknown",
                order_purchase_timestamp=purchase,
                order_approved_at=_clean(row.get("order_approved_at")),
                order_delivered_carrier_date=_clean(row.get("order_delivered_carrier_date")),
                order_delivered_customer_date=_clean(row.get("order_delivered_customer_date")),
                order_estimated_delivery_date=_clean(row.get("order_estimated_delivery_date")),
            )
            self.order_purchase[order_id] = purchase or ""

    def _load_customers(self) -> None:
        for row in _rows(self.data_dir / CSV_FILES["customers"]):
            customer_id = _clean(row.get("customer_id"))
            unique_id = _clean(row.get("customer_unique_id"))
            if customer_id and unique_id:
                self.customer_unique[customer_id] = unique_id

    def _load_items(self) -> None:
        for row in _rows(self.data_dir / CSV_FILES["items"]):
            order_id = _clean(row.get("order_id"))
            product_id = _clean(row.get("product_id"))
            seller_id = _clean(row.get("seller_id"))
            if not order_id or not product_id or not seller_id:
                continue
            self.seller_ids.add(seller_id)
            self.items.setdefault(order_id, []).append(
                ItemRow(
                    order_id=order_id,
                    order_item_id=_int(row.get("order_item_id"), 1),
                    product_id=product_id,
                    seller_id=seller_id,
                    shipping_limit_date=_clean(row.get("shipping_limit_date")) or "",
                    price=_num(row.get("price")),
                    freight_value=_num(row.get("freight_value")),
                )
            )
        # Stable ordering is part of the datastore contract.
        for rows in self.items.values():
            rows.sort(key=lambda item: item.order_item_id)

    def _load_payments(self) -> None:
        for row in _rows(self.data_dir / CSV_FILES["payments"]):
            order_id = _clean(row.get("order_id"))
            if not order_id:
                continue
            self.payments.setdefault(order_id, []).append(
                PaymentRow(
                    order_id=order_id,
                    payment_sequential=_int(row.get("payment_sequential"), 1),
                    payment_type=_clean(row.get("payment_type")) or "not_defined",
                    payment_installments=_int(row.get("payment_installments"), 0),
                    payment_value=_num(row.get("payment_value")),
                )
            )
        for rows in self.payments.values():
            rows.sort(key=lambda payment: payment.payment_sequential)

    def _load_products(self) -> None:
        for row in _rows(self.data_dir / CSV_FILES["products"]):
            product_id = _clean(row.get("product_id"))
            if product_id:
                self.product_category[product_id] = _clean(row.get("product_category_name"))
        # utf-8-sig strips the BOM this particular file ships with.
        translation = self.data_dir / CSV_FILES["category_translation"]
        if translation.exists():
            for row in _rows(translation):
                source = _clean(row.get("product_category_name"))
                english = _clean(row.get("product_category_name_english"))
                if source and english:
                    self.category_en[source] = english

    def _index_customer_orders(self) -> None:
        for order_id, order in self.orders.items():
            unique_id = self.customer_unique.get(order.customer_id)
            if unique_id:
                self.orders_by_customer_unique.setdefault(unique_id, []).append(order_id)
        for order_ids in self.orders_by_customer_unique.values():
            order_ids.sort(key=lambda oid: (self.order_purchase.get(oid) or "", oid))

    # -- lookup -----------------------------------------------------------
    def resolve_category(self, product_id: str) -> str | None:
        """Single place that decides Portuguese vs English category naming."""
        raw = self.product_category.get(product_id)
        if raw is None:
            return None
        if FLAGS.use_english_category:
            return self.category_en.get(raw, raw)
        return raw

    def has_item(self, order_id: str, order_item_id: int) -> bool:
        return any(item.order_item_id == order_item_id for item in self.items.get(order_id, []))

    def has_payment(self, order_id: str, sequential: int) -> bool:
        return any(row.payment_sequential == sequential for row in self.payments.get(order_id, []))

    def has_seller(self, seller_id: str) -> bool:
        return seller_id in self.seller_ids

    @lru_cache(maxsize=512)
    def get_bundle(self, order_id: str) -> OrderBundle:
        """Return every joined row for one order. Pure and cached."""
        order = self.orders.get(order_id)
        if order is None:
            return OrderBundle(
                order_id=order_id,
                found=False,
                order=None,
                customer_id=None,
                customer_unique_id=None,
                items=[],
                payments=[],
                product_categories={},
                sibling_order_ids=[],
            )

        items = list(self.items.get(order_id, []))
        payments = list(self.payments.get(order_id, []))
        unique_id = self.customer_unique.get(order.customer_id)
        siblings = [
            other for other in self.orders_by_customer_unique.get(unique_id or "", []) if other != order_id
        ]
        categories = {item.product_id: self.resolve_category(item.product_id) for item in items}

        return OrderBundle(
            order_id=order_id,
            found=True,
            order=order,
            customer_id=order.customer_id,
            customer_unique_id=unique_id,
            items=items,
            payments=payments,
            product_categories=categories,
            sibling_order_ids=siblings,
        )


_STORE: DataStore | None = None


def get_store(data_dir: Path | str = DATA_DIR) -> DataStore:
    """Process-wide singleton so the CSVs are parsed exactly once."""
    global _STORE
    if _STORE is None:
        _STORE = DataStore(data_dir)
    return _STORE


def summary(store: DataStore) -> dict[str, Any]:
    return {
        "orders": len(store.orders),
        "customers": len(store.customer_unique),
        "orders_with_items": len(store.items),
        "orders_with_payments": len(store.payments),
        "products": len(store.product_category),
        "sellers": len(store.seller_ids),
        "category_translations": len(store.category_en),
    }
