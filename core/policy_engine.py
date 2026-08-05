"""
core/policy_engine.py
---------------------
Deterministic implementation of EC_POLICY_V2.

NO LLM — pure Python if-else logic following the exact priority order
defined in the README. This guarantees 100% correct policy application.

The LLM is called separately (in agents/policy_agent.py) only to
produce the `confidence` score and qualitative reasoning.
"""

from __future__ import annotations

# ------------------------------------------------------------------
# Primary issue determination (strict priority order)
# ------------------------------------------------------------------

PRIMARY_ISSUES = [
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
]

ROOT_CAUSE_MAP = {
    "canceled_order_paid":     "ORDER_CANCELED_AFTER_PAYMENT",
    "unavailable_order_paid":  "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "late_delivery_seller":    "SELLER_HANDOFF_AFTER_LIMIT",
    "late_delivery_logistics": "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "valid_split_payment":     "MULTIPLE_PAYMENTS_RECONCILED",
    "unsupported_late_claim":  "DELIVERY_WITHIN_ESTIMATE",
}

MAIN_ACTION_MAP = {
    "canceled_order_paid":     "issue_full_refund",
    "unavailable_order_paid":  "issue_full_refund",
    "late_delivery_seller":    "refund_freight",
    "late_delivery_logistics": "refund_freight",
    "valid_split_payment":     "explain_valid_split_payment",
    "unsupported_late_claim":  "reject_late_refund",
}

CASE_STATUS_MAP = {
    "canceled_order_paid":     "action_required",
    "unavailable_order_paid":  "action_required",
    "late_delivery_seller":    "action_required",
    "late_delivery_logistics": "action_required",
    "valid_split_payment":     "no_action",
    "unsupported_late_claim":  "no_action",
}


def determine_primary_issue(
    order_status: str,
    payment_total: float,
    delivery_analysis: dict,
    payment_reconciliation: dict,
    payments: list[dict],
) -> tuple[str, str, str | None, float]:
    """
    Returns: (primary_issue, root_cause_code, responsible_party_type, refund_amount)
    """
    delivery_variance = delivery_analysis.get("delivery_variance_hours")
    late_seller_ids   = delivery_analysis.get("late_handoff_seller_ids", [])
    reconciled        = payment_reconciliation.get("reconciled")
    num_payments      = len(payments)
    freight_total     = payment_reconciliation.get("freight_total_brl") or 0.0

    # Priority 1 — canceled_order_paid
    if order_status == "canceled" and payment_total > 0:
        return "canceled_order_paid", ROOT_CAUSE_MAP["canceled_order_paid"], "platform", round(payment_total, 2)

    # Priority 2 — unavailable_order_paid
    if order_status == "unavailable" and payment_total > 0:
        return "unavailable_order_paid", ROOT_CAUSE_MAP["unavailable_order_paid"], "platform", round(payment_total, 2)

    # Priority 3 — late_delivery_seller
    if delivery_variance is not None and delivery_variance > 0 and late_seller_ids:
        return "late_delivery_seller", ROOT_CAUSE_MAP["late_delivery_seller"], "seller", round(freight_total, 2)

    # Priority 4 — late_delivery_logistics
    if delivery_variance is not None and delivery_variance > 0 and not late_seller_ids:
        return "late_delivery_logistics", ROOT_CAUSE_MAP["late_delivery_logistics"], "logistics_provider", round(freight_total, 2)

    # Priority 5 — valid_split_payment
    if num_payments >= 2 and reconciled:
        return "valid_split_payment", ROOT_CAUSE_MAP["valid_split_payment"], None, 0.0

    # Priority 6 — unsupported_late_claim (fallback)
    return "unsupported_late_claim", ROOT_CAUSE_MAP["unsupported_late_claim"], None, 0.0


# ------------------------------------------------------------------
# Secondary issues (order strictly per README)
# ------------------------------------------------------------------

def determine_secondary_issues(
    items: list[dict],
    payments: list[dict],
    related_order_ids: list[str],
    categories: list[str],
    seller_ids: list[str],
) -> list[str]:
    secondary: list[str] = []

    if len(items) >= 2:
        secondary.append("multi_item_order")
    if len(seller_ids) >= 2:
        secondary.append("multi_seller_order")
    if len(payments) >= 2:
        secondary.append("split_payment")
    if related_order_ids:
        secondary.append("repeat_customer")
    if len(categories) >= 2:
        secondary.append("multiple_categories")

    return secondary


# ------------------------------------------------------------------
# Resolution actions
# ------------------------------------------------------------------

def determine_actions(
    primary_issue: str,
    secondary_issues: list[str],
) -> list[str]:
    actions: list[str] = []

    # 1. Main action
    actions.append(MAIN_ACTION_MAP[primary_issue])

    # 2. Additional actions in specified order
    if primary_issue == "late_delivery_seller":
        actions.append("review_seller_handoff")
    if primary_issue == "late_delivery_logistics":
        actions.append("review_carrier_delay")
    if primary_issue in {"canceled_order_paid", "unavailable_order_paid",
                          "late_delivery_seller", "late_delivery_logistics"}:
        actions.append("verify_refund_completion")
    if "multi_seller_order" in secondary_issues:
        actions.append("coordinate_multi_seller_case")
    # verify_payment_allocation — NOT added when primary is valid_split_payment
    if "split_payment" in secondary_issues and primary_issue != "valid_split_payment":
        actions.append("verify_payment_allocation")

    return actions[:5]  # max 5


# ------------------------------------------------------------------
# Evidence IDs
# ------------------------------------------------------------------

def build_evidence_ids(
    order_id: str,
    items: list[dict],
    payments: list[dict],
    responsible_seller_ids: list[str],
    root_cause_code: str,
) -> list[str]:
    """
    Build evidence IDs from verifiable CSV data only.
    Format strictly per README.
    """
    ev: list[str] = []

    ev.append(f"order:{order_id}")

    for item in items:
        item_id = item.get("order_item_id", "")
        ev.append(f"item:{order_id}:{item_id}")

    for payment in payments:
        seq = payment.get("payment_sequential", "")
        ev.append(f"payment:{order_id}:{seq}")

    for sid in responsible_seller_ids:
        ev.append(f"seller:{sid}")

    ev.append(f"policy:{root_cause_code}")

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_ev: list[str] = []
    for e in ev:
        if e not in seen:
            seen.add(e)
            unique_ev.append(e)

    return unique_ev[:20]  # max 20


# ------------------------------------------------------------------
# Responsible parties builder
# ------------------------------------------------------------------

def build_responsible_parties(
    primary_issue: str,
    responsible_party_type: str | None,
    late_seller_ids: list[str],
) -> list[dict]:
    parties: list[dict] = []

    if responsible_party_type == "platform":
        parties.append({"party_type": "platform", "party_id": "OLIST_PLATFORM"})
    elif responsible_party_type == "seller":
        for sid in late_seller_ids[:3]:
            parties.append({"party_type": "seller", "party_id": sid})
    elif responsible_party_type == "logistics_provider":
        parties.append({"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"})

    return parties[:3]  # max 3
