"""Deterministic, source-order-preserving access to the Olist CSV datasets."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from dispute_resolution.schemas.case import (
    DeliveryAnalysis,
    PaymentReconciliation,
    SellerHandoffAnalysis,
)
from dispute_resolution.schemas.handoffs import (
    CustomerFacts,
    DeliveryFacts,
    OrderFacts,
    OrderItemFact,
    PaymentFacts,
)

_MONEY_QUANTUM = Decimal("0.01")
_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class DataIntegrityError(RuntimeError):
    """The supplied Olist files do not satisfy the repository's join contract."""


@dataclass(frozen=True, slots=True)
class DatasetSummary:
    orders: int
    customers: int
    order_items: int
    payments: int
    products: int
    sellers: int
    category_translations: int


@dataclass(frozen=True, slots=True)
class _Order:
    order_id: str
    customer_id: str
    status: str
    delivered_at: str | None
    carrier_handoff_at: str | None
    estimated_delivery_at: str | None


@dataclass(frozen=True, slots=True)
class _Customer:
    customer_id: str
    unique_id: str


@dataclass(frozen=True, slots=True)
class _Item:
    order_id: str
    item_id: int
    product_id: str
    seller_id: str
    shipping_limit_at: str | None
    price: Decimal
    freight: Decimal


@dataclass(frozen=True, slots=True)
class _Payment:
    sequential: int
    payment_type: str
    value: Decimal


def _optional(value: str | None) -> str | None:
    return value or None


def _parse_time(value: str | None) -> datetime | None:
    return datetime.strptime(value, _TIME_FORMAT) if value is not None else None


def _round_decimal(value: Decimal) -> float:
    return float(value.quantize(_MONEY_QUANTUM, rounding=ROUND_HALF_UP))


def _round_hours(value: float) -> float:
    return float(Decimal(str(value)).quantize(_MONEY_QUANTUM, rounding=ROUND_HALF_UP))


def _stable_unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


class OlistDataRepository:
    """Builds in-memory indexes once and exposes only agent-safe query methods.

    List-returning queries preserve the original CSV row order. Category names are
    returned in their source Portuguese form (`product_category_name`); agents can
    use ``translate_category`` if a later output contract explicitly needs English.
    """

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self._orders: dict[str, _Order] = {}
        self._customers: dict[str, _Customer] = {}
        self._items_by_order: dict[str, list[_Item]] = defaultdict(list)
        self._payments_by_order: dict[str, list[_Payment]] = defaultdict(list)
        self._category_by_product: dict[str, str | None] = {}
        self._category_translations: dict[str, str] = {}
        self._seller_ids: set[str] = set()
        self._orders_by_customer: dict[str, list[str]] = defaultdict(list)
        self._load()

    def assert_order_exists(self, order_id: str) -> None:
        if order_id not in self._orders:
            raise KeyError(f"Unknown claimed_order_id: {order_id}")

    def get_customer_context(self, order_id: str) -> CustomerFacts:
        order = self._require_order(order_id)
        customer = self._customers[order.customer_id]
        related = [
            candidate
            for candidate in self._orders_by_customer[customer.unique_id]
            if candidate != order_id
        ][:5]
        return CustomerFacts(
            customer_unique_id=customer.unique_id,
            related_order_ids=related,
        )

    def get_order_context(self, order_id: str) -> OrderFacts:
        order = self._require_order(order_id)
        item_facts = [self._to_item_fact(item) for item in self._items_by_order[order_id]]
        return OrderFacts(
            order_id=order.order_id,
            order_status=order.status,
            item_facts=item_facts,
            item_ids=[item.item_id for item in item_facts],
            seller_ids=_stable_unique([item.seller_id for item in item_facts]),
            product_ids=_stable_unique([item.product_id for item in item_facts]),
            category_names=_stable_unique(
                [item.category_name for item in item_facts if item.category_name is not None]
            ),
        )

    def get_payment_context(self, order_id: str) -> PaymentFacts:
        self._require_order(order_id)
        items = self._items_by_order[order_id]
        payments = self._payments_by_order[order_id]
        payment_total = sum((payment.value for payment in payments), Decimal("0"))

        if not items:
            expected_total: float | None = None
            difference: float | None = None
            reconciled: bool | None = None
            item_total = 0.0
            freight_total = 0.0
        else:
            item_sum = sum((item.price for item in items), Decimal("0"))
            freight_sum = sum((item.freight for item in items), Decimal("0"))
            expected = item_sum + freight_sum
            difference_decimal = payment_total - expected
            item_total = _round_decimal(item_sum)
            freight_total = _round_decimal(freight_sum)
            expected_total = _round_decimal(expected)
            difference = _round_decimal(difference_decimal)
            reconciled = abs(difference_decimal) <= Decimal("0.10")

        return PaymentFacts(
            payment_ids=[f"{order_id}:{payment.sequential}" for payment in payments],
            reconciliation=PaymentReconciliation(
                item_total_brl=item_total,
                freight_total_brl=freight_total,
                expected_total_brl=expected_total,
                payment_total_brl=_round_decimal(payment_total),
                difference_brl=difference,
                reconciled=reconciled,
                payment_types=_stable_unique([payment.payment_type for payment in payments]),
            ),
        )

    def get_delivery_context(self, order_id: str) -> DeliveryFacts:
        order = self._require_order(order_id)
        delivered_at = _parse_time(order.delivered_at)
        estimated_at = _parse_time(order.estimated_delivery_at)
        carrier_at = _parse_time(order.carrier_handoff_at)
        delivery_variance = (
            _round_hours((delivered_at - estimated_at).total_seconds() / 3600)
            if delivered_at is not None and estimated_at is not None
            else None
        )

        seller_limits: dict[str, datetime | None] = {}
        for item in self._items_by_order[order_id]:
            limit = _parse_time(item.shipping_limit_at)
            current = seller_limits.get(item.seller_id)
            if item.seller_id not in seller_limits or (
                limit is not None and (current is None or limit < current)
            ):
                seller_limits[item.seller_id] = limit

        seller_analysis: list[SellerHandoffAnalysis] = []
        late_sellers: list[str] = []
        for seller_id, limit_at in seller_limits.items():
            variance = (
                _round_hours((carrier_at - limit_at).total_seconds() / 3600)
                if carrier_at is not None and limit_at is not None
                else None
            )
            late = variance is not None and variance > 0
            seller_analysis.append(
                SellerHandoffAnalysis(
                    seller_id=seller_id,
                    shipping_limit_at=(
                        limit_at.strftime(_TIME_FORMAT) if limit_at is not None else None
                    ),
                    handoff_variance_hours=variance,
                    late_handoff=late,
                )
            )
            if late:
                late_sellers.append(seller_id)

        return DeliveryFacts(
            analysis=DeliveryAnalysis(
                delivered_at=order.delivered_at,
                estimated_delivery_at=order.estimated_delivery_at,
                carrier_handoff_at=order.carrier_handoff_at,
                delivery_variance_hours=delivery_variance,
                seller_handoff_analysis=seller_analysis,
                late_handoff_seller_ids=late_sellers,
            )
        )

    def translate_category(self, category_name: str | None) -> str | None:
        if category_name is None:
            return None
        return self._category_translations.get(category_name)

    def summary(self) -> DatasetSummary:
        return DatasetSummary(
            orders=len(self._orders),
            customers=len(self._customers),
            order_items=sum(len(items) for items in self._items_by_order.values()),
            payments=sum(len(payments) for payments in self._payments_by_order.values()),
            products=len(self._category_by_product),
            sellers=len(self._seller_ids),
            category_translations=len(self._category_translations),
        )

    def _require_order(self, order_id: str) -> _Order:
        self.assert_order_exists(order_id)
        return self._orders[order_id]

    def _to_item_fact(self, item: _Item) -> OrderItemFact:
        return OrderItemFact(
            item_id=f"{item.order_id}:{item.item_id}",
            order_item_id=item.item_id,
            product_id=item.product_id,
            seller_id=item.seller_id,
            shipping_limit_at=item.shipping_limit_at,
            price_brl=_round_decimal(item.price),
            freight_brl=_round_decimal(item.freight),
            category_name=self._category_by_product.get(item.product_id),
        )

    def _load(self) -> None:
        self._load_customers()
        self._load_orders()
        self._load_items()
        self._load_payments()
        self._load_products()
        self._load_sellers()
        self._load_translations()
        self._index_customer_orders()

    def _rows(self, filename: str, *, encoding: str = "utf-8"):
        path = self.data_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Required Olist dataset is missing: {path}")
        with path.open("r", newline="", encoding=encoding) as handle:
            yield from csv.DictReader(handle)

    def _load_customers(self) -> None:
        for row in self._rows("olist_customers_dataset.csv"):
            record = _Customer(
                customer_id=row["customer_id"], unique_id=row["customer_unique_id"]
            )
            self._customers[record.customer_id] = record

    def _load_orders(self) -> None:
        for row in self._rows("olist_orders_dataset.csv"):
            record = _Order(
                order_id=row["order_id"],
                customer_id=row["customer_id"],
                status=row["order_status"],
                delivered_at=_optional(row["order_delivered_customer_date"]),
                carrier_handoff_at=_optional(row["order_delivered_carrier_date"]),
                estimated_delivery_at=_optional(row["order_estimated_delivery_date"]),
            )
            self._orders[record.order_id] = record

    def _load_items(self) -> None:
        for row in self._rows("olist_order_items_dataset.csv"):
            item = _Item(
                order_id=row["order_id"],
                item_id=int(row["order_item_id"]),
                product_id=row["product_id"],
                seller_id=row["seller_id"],
                shipping_limit_at=_optional(row["shipping_limit_date"]),
                price=Decimal(row["price"]),
                freight=Decimal(row["freight_value"]),
            )
            self._items_by_order[item.order_id].append(item)

    def _load_payments(self) -> None:
        for row in self._rows("olist_order_payments_dataset.csv"):
            payment = _Payment(
                sequential=int(row["payment_sequential"]),
                payment_type=row["payment_type"],
                value=Decimal(row["payment_value"]),
            )
            self._payments_by_order[row["order_id"]].append(payment)

    def _load_products(self) -> None:
        for row in self._rows("olist_products_dataset.csv"):
            self._category_by_product[row["product_id"]] = _optional(
                row["product_category_name"]
            )

    def _load_sellers(self) -> None:
        for row in self._rows("olist_sellers_dataset.csv"):
            self._seller_ids.add(row["seller_id"])

    def _load_translations(self) -> None:
        for row in self._rows(
            "product_category_name_translation.csv", encoding="utf-8-sig"
        ):
            self._category_translations[row["product_category_name"]] = row[
                "product_category_name_english"
            ]

    def _index_customer_orders(self) -> None:
        for order in self._orders.values():
            customer = self._customers.get(order.customer_id)
            if customer is None:
                raise DataIntegrityError(
                    f"Order {order.order_id} references missing customer {order.customer_id}"
                )
            self._orders_by_customer[customer.unique_id].append(order.order_id)

