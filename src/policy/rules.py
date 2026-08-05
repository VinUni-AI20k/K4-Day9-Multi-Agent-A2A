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


def _dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _primary(order: Any, payment: Any, delivery: Any) -> tuple[str, str, list[tuple[str, str]], float, str]:
    status = order.order_status
    payment_total = float(payment.payment_total_brl)
    freight = float(order.freight_total_brl or 0.0)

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


def _confidence(bundle: Any | None, order: Any, payment: Any, delivery: Any, primary: str, conflict: bool) -> float:
    value = 1.0
    if bundle is not None and not bundle.found:
        # Ambiguity decision Q9 defines the missing-order skeleton at exactly
        # 0.10; do not compound deductions for facts that cannot exist.
        return 0.10
    if order.item_count == 0:
        value -= 0.15
    if delivery.delivery_variance_hours is None and primary.startswith("late_"):
        value -= 0.20
    if payment.reconciled is False:
        value -= 0.10
    if delivery.carrier_handoff_at is None and primary == "late_delivery_seller":
        value -= 0.15
    # The policy text deliberately uses ``or 99``; zero therefore is not near-threshold.
    if abs(delivery.delivery_variance_hours or 99) < 1:
        value -= 0.05
    if conflict:
        value -= 0.10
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
    return DecisionResult(
        primary_issue=primary,
        secondary_issues=secondary,
        case_status="action_required" if refund > 0 else "no_action",
        confidence=_confidence(bundle, order, payment, delivery, primary, llm_flagged_conflict),
        ranked_causes=[RankedCauseResult(cause, 1)],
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
