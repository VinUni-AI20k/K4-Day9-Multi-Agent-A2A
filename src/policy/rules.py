"""Pure, deterministic implementation of EC_POLICY_V2.

This module intentionally performs no I/O and makes no LLM calls.  It accepts
objects with the attributes defined in ``src.contracts`` so it can also be
tested with small fixture objects before the shared contract is available.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable, Sequence


@dataclass(frozen=True)
class RankedCauseResult:
    cause_code: str
    rank: int


@dataclass(frozen=True)
class ResponsiblePartyResult:
    party_type: str
    party_id: str


@dataclass(frozen=True)
class DecisionResult:
    primary_issue: str
    secondary_issues: list[str]
    case_status: str
    confidence: float
    ranked_causes: list[RankedCauseResult]
    responsible_parties: list[ResponsiblePartyResult]
    recommended_refund_brl: float
    resolution_actions: list[str]
    rationale: str = ""

    def model_dump(self) -> dict[str, Any]:
        """Pydantic-compatible serialization used during early integration."""
        return asdict(self)


def _seller_two_causes() -> bool:
    """Read the flag lazily so this module stays importable without config."""
    try:
        from src.config import FLAGS

        return bool(FLAGS.seller_two_causes)
    except Exception:
        return True


def _dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _primary(order: Any, payment: Any, delivery: Any) -> tuple[str, str, list[tuple[str, str]], float, str]:
    status = order.order_status
    payment_total = float(payment.payment_total_brl)
    # freight_total_brl is None only when the order has no item row; a genuine
    # 0.0 freight must survive, so test for None explicitly.
    freight = 0.0 if order.freight_total_brl is None else float(order.freight_total_brl)

    if status == "canceled" and payment_total > 0:
        return ("canceled_order_paid", "ORDER_CANCELED_AFTER_PAYMENT", [("platform", "OLIST_PLATFORM")], payment_total, "issue_full_refund")
    if status == "unavailable" and payment_total > 0:
        return ("unavailable_order_paid", "ORDER_UNAVAILABLE_AFTER_PAYMENT", [("platform", "OLIST_PLATFORM")], payment_total, "issue_full_refund")
    if delivery.is_late_delivery and delivery.late_handoff_seller_ids:
        parties = [("seller", sid) for sid in delivery.late_handoff_seller_ids]
        return ("late_delivery_seller", "SELLER_HANDOFF_AFTER_LIMIT", parties, freight, "refund_freight")
    if delivery.is_late_delivery and not delivery.late_handoff_seller_ids:
        return ("late_delivery_logistics", "CARRIER_DELIVERED_AFTER_ESTIMATE", [("logistics_provider", "LOGISTICS_PROVIDER")], freight, "refund_freight")
    if payment.payment_row_count >= 2 and payment.reconciled is True:
        return ("valid_split_payment", "MULTIPLE_PAYMENTS_RECONCILED", [], 0.0, "explain_valid_split_payment")
    return ("unsupported_late_claim", "DELIVERY_WITHIN_ESTIMATE", [], 0.0, "reject_late_refund")


def _secondary(order: Any, payment: Any, customer: Any) -> list[str]:
    result: list[str] = []
    if order.item_count >= 2:
        result.append("multi_item_order")
    if order.seller_count >= 2:
        result.append("multi_seller_order")
    if payment.payment_row_count >= 2:
        result.append("split_payment")
    if customer.is_repeat_customer:
        result.append("repeat_customer")
    if order.category_count >= 2:
        result.append("multiple_categories")
    return result


# Confidence is keyed to how directly the source rows prove the primary issue.
# A terminal order status is stated outright in `orders`; a seller handoff
# breach needs two timestamps to line up; rejecting a claim rests on the absence
# of evidence, which is the weakest position. The README gives exactly one
# concrete value -- 0.92 on a late_delivery_seller case -- and this table
# reproduces it.
BASE_CONFIDENCE = {
    "canceled_order_paid": 0.95,
    "unavailable_order_paid": 0.95,
    "late_delivery_seller": 0.92,
    "late_delivery_logistics": 0.90,
    "valid_split_payment": 0.88,
    "unsupported_late_claim": 0.85,
}


def _confidence(bundle: Any | None, order: Any, payment: Any, delivery: Any, primary: str, conflict: bool) -> float:
    if bundle is not None and not bundle.found:
        # Nothing was resolved, so nothing is claimed with confidence.
        return 0.10
    value = BASE_CONFIDENCE.get(primary, 0.85)
    # A reviewer conflict is the only thing allowed to move the figure, and only
    # downwards; it never changes the decision itself.
    if conflict:
        value -= 0.05
    return round(max(0.05, min(1.0, value)), 2)


def decide(order: Any, payment: Any, delivery: Any, customer: Any, *, bundle: Any | None = None, llm_flagged_conflict: bool = False, rationale: str = "") -> DecisionResult:
    """Return the first matching EC_POLICY_V2 decision.

    ``bundle`` is optional for fixture-driven unit tests; production should pass
    it so the not-found confidence rule can be applied.
    """
    primary, cause, raw_parties, refund, main_action = _primary(order, payment, delivery)
    secondary = _secondary(order, payment, customer)
    refund = round(refund, 2)
    actions = [main_action]
    if primary == "late_delivery_seller":
        actions.append("review_seller_handoff")
    elif primary == "late_delivery_logistics":
        actions.append("review_carrier_delay")
    if refund > 0:
        actions.append("verify_refund_completion")
    if "multi_seller_order" in secondary:
        actions.append("coordinate_multi_seller_case")
    if "split_payment" in secondary and primary != "valid_split_payment":
        actions.append("verify_payment_allocation")

    parties = [ResponsiblePartyResult(kind, party_id) for kind, party_id in raw_parties[:3]]

    ranked = [RankedCauseResult(cause, 1)]
    if _seller_two_causes() and primary == "late_delivery_seller":
        # The order was late *and* the seller missed the handoff window; both
        # statements are grounded in the same timestamps.
        ranked.append(RankedCauseResult("CARRIER_DELIVERED_AFTER_ESTIMATE", 2))

    return DecisionResult(
        primary_issue=primary,
        secondary_issues=secondary,
        case_status="action_required" if refund > 0 else "no_action",
        confidence=_confidence(bundle, order, payment, delivery, primary, llm_flagged_conflict),
        ranked_causes=ranked,
        responsible_parties=parties,
        recommended_refund_brl=refund,
        resolution_actions=actions[:5],
        rationale=rationale,
    )


def build_evidence_ids(bundle: Any, decision: DecisionResult) -> list[str]:
    """Build grounded evidence IDs in the sole ordering allowed by the policy."""
    if not bundle.found:
        return []
    order_id = bundle.order_id
    evidence = [f"order:{order_id}"]
    evidence.extend(f"item:{order_id}:{item.order_item_id}" for item in bundle.items[:5])
    evidence.extend(f"payment:{order_id}:{row.payment_sequential}" for row in bundle.payments[:5])
    evidence.extend(
        f"seller:{party.party_id}"
        for party in decision.responsible_parties
        if party.party_type == "seller"
    )
    evidence.append(f"policy:{decision.ranked_causes[0].cause_code}")
    return _dedupe(evidence)[:20]
