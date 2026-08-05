"""
Output builder — OWNED BY PERSON C.

Assembles final CaseOutput JSON from domain + policy results.
"""

from __future__ import annotations

from src.constants import (
    CURRENCY,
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
from src.domain.order_product import build_payment_id
from src.types import (
    CaseInput,
    CaseOutput,
    CustomerResult,
    DeliveryResult,
    OrderProductResult,
    PaymentResult,
    PolicyResult,
)


def _cap(values: list, limit: int) -> list:
    return list(values or [])[:limit]


def _round_brl(value: float) -> float:
    return round(float(value), 2)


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
    payment_ids = []
    for payment in payments:
        payment_sequential = payment.get("payment_sequential")
        if payment_sequential:
            payment_ids.append(build_payment_id(order_id, payment_sequential))

    order_ids = order_product.get("order_ids") or [order_id]

    return {
        "case_id": case_input["case_id"],
        "case_assessment": {
            "primary_issue": policy["primary_issue"],
            "secondary_issues": list(policy["secondary_issues"]),
            "case_status": policy["case_status"],
            "confidence": policy["confidence"],
        },
        "affected_entities": {
            "order_ids": _cap(order_ids, MAX_ORDER_IDS),
            "item_ids": _cap(order_product["item_ids"], MAX_ITEM_IDS),
            "seller_ids": _cap(order_product["seller_ids"], MAX_SELLER_IDS),
            "payment_ids": _cap(payment_ids, MAX_PAYMENT_IDS),
        },
        "customer_context": {
            "customer_unique_id": customer["customer_unique_id"],
            "related_order_ids": _cap(
                customer["related_order_ids"], MAX_RELATED_ORDER_IDS
            ),
        },
        "product_context": {
            "product_ids": _cap(order_product["product_ids"], MAX_PRODUCT_IDS),
            "category_names": _cap(
                order_product["category_names"], MAX_CATEGORY_NAMES
            ),
        },
        "delivery_analysis": {
            "delivered_at": delivery["delivered_at"],
            "estimated_delivery_at": delivery["estimated_delivery_at"],
            "carrier_handoff_at": delivery["carrier_handoff_at"],
            "delivery_variance_hours": delivery["delivery_variance_hours"],
            "seller_handoff_analysis": list(delivery["seller_handoff_analysis"]),
            "late_handoff_seller_ids": _cap(
                delivery["late_handoff_seller_ids"], MAX_SELLER_IDS
            ),
        },
        "payment_reconciliation": payment_recon,
        "root_cause_analysis": {
            "ranked_causes": _cap(policy["ranked_causes"], MAX_ROOT_CAUSES),
            "responsible_parties": _cap(
                policy["responsible_parties"], MAX_RESPONSIBLE_PARTIES
            ),
        },
        "evidence_ids": _cap(policy["evidence_ids"], MAX_EVIDENCE_IDS),
        "financial_resolution": {
            "currency": CURRENCY,
            "recommended_refund_brl": _round_brl(
                policy["recommended_refund_brl"]
            ),
        },
        "resolution_actions": _cap(
            policy["resolution_actions"], MAX_RESOLUTION_ACTIONS
        ),
    }
