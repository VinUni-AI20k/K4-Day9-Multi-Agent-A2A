"""Read-only data boundary implemented later by the shared data layer."""

from __future__ import annotations

from typing import Protocol

from dispute_resolution.schemas.handoffs import (
    CustomerFacts,
    DeliveryFacts,
    OrderFacts,
    PaymentFacts,
)


class DataRepository(Protocol):
    def assert_order_exists(self, order_id: str) -> None: ...

    def get_customer_context(self, order_id: str) -> CustomerFacts: ...

    def get_order_context(self, order_id: str) -> OrderFacts: ...

    def get_payment_context(self, order_id: str) -> PaymentFacts: ...

    def get_delivery_context(self, order_id: str) -> DeliveryFacts: ...

