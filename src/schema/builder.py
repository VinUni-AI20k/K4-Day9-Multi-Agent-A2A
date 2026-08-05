"""
Output builder — OWNED BY PERSON C.

Assembles final CaseOutput JSON from domain + policy results.
"""

from __future__ import annotations

from src.constants import (
    MAX_CATEGORY_NAMES,
    MAX_EVIDENCE_IDS,
    MAX_ITEM_IDS,
    MAX_ORDER_IDS,
    MAX_PAYMENT_IDS,
    MAX_PRODUCT_IDS,
    MAX_RELATED_ORDER_IDS,
    MAX_RESOLUTION_ACTIONS,
    MAX_RESPONSIBLE_PARTIES,
    MAX_ROOT_CAUSES,
    MAX_SELLER_IDS,
)
from src.domain.order_product import build_item_id, build_payment_id
from src.types import (
    CaseInput,
    CaseOutput,
    CustomerResult,
    DeliveryResult,
    OrderProductResult,
    PaymentResult,
    PolicyResult,
)


def build_output(
    case_input: CaseInput,
    order_id: str,
    customer: CustomerResult,
    order_product: OrderProductResult,
    delivery: DeliveryResult,
    payment_recon: PaymentResult,
    policy: PolicyResult,
    payments: list[dict],
) -> CaseOutput:
    """
    Person C: assemble README output schema.

    affected_entities.payment_ids = build_payment_id(order_id, sequential)
    Do NOT put related_order_ids in affected_entities.
    """
    raise NotImplementedError("Person C: implement build_output")
