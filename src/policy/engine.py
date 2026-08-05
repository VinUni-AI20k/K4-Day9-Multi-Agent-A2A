"""
Policy engine — OWNED BY PERSON C.

Pure function: applies EC_POLICY_V2 in priority order.
"""

from __future__ import annotations

from src.constants import (
    MAX_EVIDENCE_IDS,
    MAX_ITEM_IDS,
    MAX_PAYMENT_IDS,
    MAX_RESOLUTION_ACTIONS,
    MAX_RESPONSIBLE_PARTIES,
    PRIMARY_TO_MAIN_ACTION,
    PRIMARY_TO_ROOT_CAUSE,
    SECONDARY_ISSUE_ORDER,
)
from src.types import (
    CustomerResult,
    DeliveryResult,
    ItemRow,
    OrderProductResult,
    OrderRow,
    PaymentResult,
    PaymentRow,
    PolicyResult,
)


def _as_float(value: object) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)


def _stable_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _append_unique(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


def _cap_evidence(evidence_ids: list[str], policy_evidence_id: str) -> list[str]:
    if len(evidence_ids) <= MAX_EVIDENCE_IDS:
        return evidence_ids

    capped = evidence_ids[:MAX_EVIDENCE_IDS]
    if policy_evidence_id not in capped:
        capped[-1] = policy_evidence_id
    return capped


def apply_policy_v2(
    order: OrderRow,
    items: list[ItemRow],
    payments: list[PaymentRow],
    delivery: DeliveryResult,
    payment_recon: PaymentResult,
    customer: CustomerResult,
    order_product: OrderProductResult,
) -> PolicyResult:
    """
    Person C: implement full EC_POLICY_V2.

    See src/constants.py for primary/secondary order and mappings.
    See TEAM_GUIDE.md section "Person C" for action/evidence rules.
    """
    order_id = order.get("order_id") or (order_product.get("order_ids") or [""])[0]
    order_status = order.get("order_status", "")
    payment_total_brl = _as_float(payment_recon.get("payment_total_brl"))
    freight_total_brl = _as_float(payment_recon.get("freight_total_brl"))
    reconciled = payment_recon.get("reconciled") is True
    payment_count = len(payments)

    delivery_variance = delivery.get("delivery_variance_hours")
    late_delivery = delivery_variance is not None and delivery_variance > 0
    late_handoff_seller_ids = _stable_unique(delivery.get("late_handoff_seller_ids", []))
    has_late_handoff = bool(late_handoff_seller_ids)

    if order_status == "canceled" and payment_total_brl > 0:
        primary_issue = "canceled_order_paid"
    elif order_status == "unavailable" and payment_total_brl > 0:
        primary_issue = "unavailable_order_paid"
    elif late_delivery and has_late_handoff:
        primary_issue = "late_delivery_seller"
    elif late_delivery and not has_late_handoff:
        primary_issue = "late_delivery_logistics"
    elif payment_count >= 2 and reconciled:
        primary_issue = "valid_split_payment"
    elif not late_delivery and reconciled:
        primary_issue = "unsupported_late_claim"
    else:
        # EC_POLICY_V2 has no explicit unreconciled/non-delivery fallback.
        # Keep the output schema valid and non-refund by using the closest
        # deterministic no-action policy bucket.
        primary_issue = "unsupported_late_claim"

    item_count = len(items) if items else len(order_product.get("item_ids", []))
    item_seller_ids = _stable_unique([item.get("seller_id", "") for item in items])
    seller_ids = item_seller_ids or _stable_unique(order_product.get("seller_ids", []))
    category_names = _stable_unique(order_product.get("category_names", []))

    secondary_conditions = {
        "multi_item_order": item_count >= 2,
        "multi_seller_order": len(seller_ids) >= 2,
        "split_payment": payment_count >= 2,
        "repeat_customer": bool(customer.get("related_order_ids", [])),
        "multiple_categories": len(category_names) >= 2,
    }
    secondary_issues = [
        issue
        for issue in SECONDARY_ISSUE_ORDER
        if secondary_conditions.get(issue, False)
    ]

    if primary_issue in {"canceled_order_paid", "unavailable_order_paid"}:
        recommended_refund_brl = round(payment_total_brl, 2)
    elif primary_issue in {"late_delivery_seller", "late_delivery_logistics"}:
        recommended_refund_brl = round(freight_total_brl, 2)
    else:
        recommended_refund_brl = 0.0

    case_status = "action_required" if recommended_refund_brl > 0 else "no_action"
    root_cause = PRIMARY_TO_ROOT_CAUSE[primary_issue]

    responsible_parties = []
    if primary_issue in {"canceled_order_paid", "unavailable_order_paid"}:
        responsible_parties.append(
            {"party_type": "platform", "party_id": "OLIST_PLATFORM"}
        )
    elif primary_issue == "late_delivery_seller":
        for seller_id in late_handoff_seller_ids[:MAX_RESPONSIBLE_PARTIES]:
            responsible_parties.append(
                {"party_type": "seller", "party_id": seller_id}
            )
    elif primary_issue == "late_delivery_logistics":
        responsible_parties.append(
            {
                "party_type": "logistics_provider",
                "party_id": "LOGISTICS_PROVIDER",
            }
        )

    resolution_actions: list[str] = []
    _append_unique(resolution_actions, PRIMARY_TO_MAIN_ACTION[primary_issue])
    if has_late_handoff:
        _append_unique(resolution_actions, "review_seller_handoff")
    if primary_issue == "late_delivery_logistics":
        _append_unique(resolution_actions, "review_carrier_delay")
    if recommended_refund_brl > 0:
        _append_unique(resolution_actions, "verify_refund_completion")
    if "multi_seller_order" in secondary_issues:
        _append_unique(resolution_actions, "coordinate_multi_seller_case")
    if payment_count >= 2 and primary_issue != "valid_split_payment":
        _append_unique(resolution_actions, "verify_payment_allocation")
    resolution_actions = resolution_actions[:MAX_RESOLUTION_ACTIONS]

    evidence_ids: list[str] = []
    _append_unique(evidence_ids, f"order:{order_id}")
    item_ids = order_product.get("item_ids", [])
    if not item_ids:
        item_ids = [
            f"{order_id}:{item['order_item_id']}"
            for item in items
            if item.get("order_item_id")
        ]
    for item_id in item_ids[:MAX_ITEM_IDS]:
        _append_unique(evidence_ids, f"item:{item_id}")
    for payment in payments[:MAX_PAYMENT_IDS]:
        payment_sequential = payment.get("payment_sequential")
        if payment_sequential:
            _append_unique(evidence_ids, f"payment:{order_id}:{payment_sequential}")
    for party in responsible_parties:
        if party["party_type"] == "seller":
            _append_unique(evidence_ids, f"seller:{party['party_id']}")
    policy_evidence_id = f"policy:{root_cause}"
    _append_unique(evidence_ids, policy_evidence_id)
    evidence_ids = _cap_evidence(evidence_ids, policy_evidence_id)

    return {
        "primary_issue": primary_issue,
        "secondary_issues": secondary_issues,
        "case_status": case_status,
        "confidence": 1.0,
        "ranked_causes": [{"cause_code": root_cause, "rank": 1}],
        "responsible_parties": responsible_parties,
        "recommended_refund_brl": recommended_refund_brl,
        "resolution_actions": resolution_actions,
        "evidence_ids": evidence_ids,
    }
