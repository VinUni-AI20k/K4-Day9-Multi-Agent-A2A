"""
Output verifier — OWNED BY PERSON C.

Returns list of error strings. Empty list = pass (safe to write output).
"""

from __future__ import annotations

import re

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
    PRIMARY_TO_MAIN_ACTION,
    PRIMARY_TO_ROOT_CAUSE,
    PRIMARY_ISSUES,
    SECONDARY_ISSUE_ORDER,
)
from src.types import CaseOutput


TOP_LEVEL_KEYS = {
    "case_id",
    "case_assessment",
    "affected_entities",
    "customer_context",
    "product_context",
    "delivery_analysis",
    "payment_reconciliation",
    "root_cause_analysis",
    "evidence_ids",
    "financial_resolution",
    "resolution_actions",
}
CASE_ASSESSMENT_KEYS = {
    "primary_issue",
    "secondary_issues",
    "case_status",
    "confidence",
}
AFFECTED_ENTITIES_KEYS = {"order_ids", "item_ids", "seller_ids", "payment_ids"}
CUSTOMER_CONTEXT_KEYS = {"customer_unique_id", "related_order_ids"}
PRODUCT_CONTEXT_KEYS = {"product_ids", "category_names"}
DELIVERY_ANALYSIS_KEYS = {
    "delivered_at",
    "estimated_delivery_at",
    "carrier_handoff_at",
    "delivery_variance_hours",
    "seller_handoff_analysis",
    "late_handoff_seller_ids",
}
SELLER_HANDOFF_KEYS = {
    "seller_id",
    "shipping_limit_at",
    "handoff_variance_hours",
    "late_handoff",
}
PAYMENT_RECONCILIATION_KEYS = {
    "currency",
    "item_total_brl",
    "freight_total_brl",
    "expected_total_brl",
    "payment_total_brl",
    "difference_brl",
    "reconciled",
    "payment_types",
}
ROOT_CAUSE_ANALYSIS_KEYS = {"ranked_causes", "responsible_parties"}
RANKED_CAUSE_KEYS = {"cause_code", "rank"}
RESPONSIBLE_PARTY_KEYS = {"party_type", "party_id"}
FINANCIAL_RESOLUTION_KEYS = {"currency", "recommended_refund_brl"}

ORDER_TOKEN = r"[0-9a-f]{32}"
ORDER_EVIDENCE_RE = re.compile(rf"^order:({ORDER_TOKEN})$")
ITEM_EVIDENCE_RE = re.compile(rf"^item:({ORDER_TOKEN}):(\d+)$")
PAYMENT_EVIDENCE_RE = re.compile(rf"^payment:({ORDER_TOKEN}):(\d+)$")
SELLER_EVIDENCE_RE = re.compile(rf"^seller:({ORDER_TOKEN})$")
POLICY_EVIDENCE_RE = re.compile(r"^policy:([A-Z_]+)$")
ENTITY_ID_RE = re.compile(rf"^{ORDER_TOKEN}$")
ORDER_SCOPED_ID_RE = re.compile(rf"^({ORDER_TOKEN}):(\d+)$")
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

ROOT_CAUSE_CODES = set(PRIMARY_TO_ROOT_CAUSE.values())
ALLOWED_ACTIONS = set(PRIMARY_TO_MAIN_ACTION.values()) | {
    "review_seller_handoff",
    "review_carrier_delay",
    "verify_refund_completion",
    "coordinate_multi_seller_case",
    "verify_payment_allocation",
}
ALLOWED_PARTY_TYPES = {"platform", "seller", "logistics_provider"}


def _check_keys(value: object, expected: set[str], path: str, errors: list[str]) -> dict:
    if not isinstance(value, dict):
        errors.append(f"{path} must be an object")
        return {}

    actual = set(value.keys())
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing:
        errors.append(f"{path} missing keys: {missing}")
    if extra:
        errors.append(f"{path} has unexpected keys: {extra}")
    return value


def _check_list(
    value: object,
    path: str,
    errors: list[str],
    max_len: int | None = None,
) -> list:
    if not isinstance(value, list):
        errors.append(f"{path} must be a list")
        return []
    if max_len is not None and len(value) > max_len:
        errors.append(f"{path} exceeds max length {max_len}: {len(value)}")
    return value


def _check_timestamp(value: object, path: str, errors: list[str]) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not TIMESTAMP_RE.fullmatch(value):
        errors.append(f"{path} must be CSV timestamp format or null")


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_number_or_none(value: object, path: str, errors: list[str]) -> None:
    if value is None:
        return
    if not _is_number(value):
        errors.append(f"{path} must be a number or null")
        return
    if round(float(value), 2) != float(value):
        errors.append(f"{path} must be rounded to 2 decimals")


def _check_required_number(value: object, path: str, errors: list[str]) -> None:
    if not _is_number(value):
        errors.append(f"{path} must be a number")
        return
    if round(float(value), 2) != float(value):
        errors.append(f"{path} must be rounded to 2 decimals")


def _check_string_list(values: list, path: str, errors: list[str]) -> None:
    for index, value in enumerate(values):
        if not isinstance(value, str):
            errors.append(f"{path}[{index}] must be a string")


def verify_output(output: CaseOutput) -> list[str]:
    """
    Person C: validate schema, limits, evidence format, enum values.

    Hard gate failures here = 0 points for the case on leaderboard.
    """
    errors: list[str] = []

    root = _check_keys(output, TOP_LEVEL_KEYS, "output", errors)
    case_assessment = _check_keys(
        root.get("case_assessment"), CASE_ASSESSMENT_KEYS, "case_assessment", errors
    )
    affected_entities = _check_keys(
        root.get("affected_entities"),
        AFFECTED_ENTITIES_KEYS,
        "affected_entities",
        errors,
    )
    customer_context = _check_keys(
        root.get("customer_context"),
        CUSTOMER_CONTEXT_KEYS,
        "customer_context",
        errors,
    )
    product_context = _check_keys(
        root.get("product_context"),
        PRODUCT_CONTEXT_KEYS,
        "product_context",
        errors,
    )
    delivery_analysis = _check_keys(
        root.get("delivery_analysis"),
        DELIVERY_ANALYSIS_KEYS,
        "delivery_analysis",
        errors,
    )
    payment_reconciliation = _check_keys(
        root.get("payment_reconciliation"),
        PAYMENT_RECONCILIATION_KEYS,
        "payment_reconciliation",
        errors,
    )
    root_cause_analysis = _check_keys(
        root.get("root_cause_analysis"),
        ROOT_CAUSE_ANALYSIS_KEYS,
        "root_cause_analysis",
        errors,
    )
    financial_resolution = _check_keys(
        root.get("financial_resolution"),
        FINANCIAL_RESOLUTION_KEYS,
        "financial_resolution",
        errors,
    )

    case_id = root.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        errors.append("case_id must be a non-empty string")

    primary_issue = case_assessment.get("primary_issue")
    if primary_issue not in PRIMARY_ISSUES:
        errors.append(f"case_assessment.primary_issue invalid: {primary_issue!r}")

    secondary_issues = _check_list(
        case_assessment.get("secondary_issues"),
        "case_assessment.secondary_issues",
        errors,
        len(SECONDARY_ISSUE_ORDER),
    )
    secondary_positions: list[int] = []
    seen_secondary: set[str] = set()
    for issue in secondary_issues:
        if issue not in SECONDARY_ISSUE_ORDER:
            errors.append(f"case_assessment.secondary_issues invalid: {issue!r}")
            continue
        if issue in seen_secondary:
            errors.append(f"case_assessment.secondary_issues duplicate: {issue!r}")
        seen_secondary.add(issue)
        secondary_positions.append(SECONDARY_ISSUE_ORDER.index(issue))
    if secondary_positions != sorted(secondary_positions):
        errors.append("case_assessment.secondary_issues not in policy order")

    case_status = case_assessment.get("case_status")
    if case_status not in {"action_required", "no_action"}:
        errors.append(f"case_assessment.case_status invalid: {case_status!r}")

    confidence = case_assessment.get("confidence")
    if not _is_number(confidence) or not 0 <= float(confidence) <= 1:
        errors.append("case_assessment.confidence must be in [0, 1]")

    order_ids = _check_list(
        affected_entities.get("order_ids"),
        "affected_entities.order_ids",
        errors,
        MAX_ORDER_IDS,
    )
    item_ids = _check_list(
        affected_entities.get("item_ids"),
        "affected_entities.item_ids",
        errors,
        MAX_ITEM_IDS,
    )
    seller_ids = _check_list(
        affected_entities.get("seller_ids"),
        "affected_entities.seller_ids",
        errors,
        MAX_SELLER_IDS,
    )
    payment_ids = _check_list(
        affected_entities.get("payment_ids"),
        "affected_entities.payment_ids",
        errors,
        MAX_PAYMENT_IDS,
    )
    related_order_ids = _check_list(
        customer_context.get("related_order_ids"),
        "customer_context.related_order_ids",
        errors,
        MAX_RELATED_ORDER_IDS,
    )
    product_ids = _check_list(
        product_context.get("product_ids"),
        "product_context.product_ids",
        errors,
        MAX_PRODUCT_IDS,
    )
    category_names = _check_list(
        product_context.get("category_names"),
        "product_context.category_names",
        errors,
        MAX_CATEGORY_NAMES,
    )
    ranked_causes = _check_list(
        root_cause_analysis.get("ranked_causes"),
        "root_cause_analysis.ranked_causes",
        errors,
        MAX_ROOT_CAUSES,
    )
    responsible_parties = _check_list(
        root_cause_analysis.get("responsible_parties"),
        "root_cause_analysis.responsible_parties",
        errors,
        MAX_RESPONSIBLE_PARTIES,
    )
    evidence_ids = _check_list(
        root.get("evidence_ids"), "evidence_ids", errors, MAX_EVIDENCE_IDS
    )
    resolution_actions = _check_list(
        root.get("resolution_actions"),
        "resolution_actions",
        errors,
        MAX_RESOLUTION_ACTIONS,
    )
    late_handoff_seller_ids = _check_list(
        delivery_analysis.get("late_handoff_seller_ids"),
        "delivery_analysis.late_handoff_seller_ids",
        errors,
        MAX_SELLER_IDS,
    )

    for path, values in (
        ("affected_entities.order_ids", order_ids),
        ("affected_entities.item_ids", item_ids),
        ("affected_entities.seller_ids", seller_ids),
        ("affected_entities.payment_ids", payment_ids),
        ("customer_context.related_order_ids", related_order_ids),
        ("product_context.product_ids", product_ids),
        ("product_context.category_names", category_names),
        ("evidence_ids", evidence_ids),
        ("resolution_actions", resolution_actions),
        ("delivery_analysis.late_handoff_seller_ids", late_handoff_seller_ids),
    ):
        _check_string_list(values, path, errors)

    if len(order_ids) != 1:
        errors.append("affected_entities.order_ids must contain exactly claimed order")
    for order_id in order_ids + related_order_ids:
        if isinstance(order_id, str) and not ENTITY_ID_RE.fullmatch(order_id):
            errors.append(f"order id has invalid format: {order_id!r}")
    for item_id in item_ids:
        if isinstance(item_id, str) and not ORDER_SCOPED_ID_RE.fullmatch(item_id):
            errors.append(f"item id has invalid format: {item_id!r}")
    for seller_id in seller_ids + late_handoff_seller_ids:
        if isinstance(seller_id, str) and not ENTITY_ID_RE.fullmatch(seller_id):
            errors.append(f"seller id has invalid format: {seller_id!r}")
    for payment_id in payment_ids:
        if isinstance(payment_id, str) and not ORDER_SCOPED_ID_RE.fullmatch(payment_id):
            errors.append(f"payment id has invalid format: {payment_id!r}")

    overlap = set(order_ids) & set(related_order_ids)
    if overlap:
        errors.append(
            "customer_context.related_order_ids must not appear in "
            f"affected_entities.order_ids: {sorted(overlap)}"
        )

    customer_unique_id = customer_context.get("customer_unique_id")
    if customer_unique_id is not None and not isinstance(customer_unique_id, str):
        errors.append("customer_context.customer_unique_id must be string or null")

    _check_timestamp(delivery_analysis.get("delivered_at"), "delivery_analysis.delivered_at", errors)
    _check_timestamp(
        delivery_analysis.get("estimated_delivery_at"),
        "delivery_analysis.estimated_delivery_at",
        errors,
    )
    _check_timestamp(
        delivery_analysis.get("carrier_handoff_at"),
        "delivery_analysis.carrier_handoff_at",
        errors,
    )
    _check_number_or_none(
        delivery_analysis.get("delivery_variance_hours"),
        "delivery_analysis.delivery_variance_hours",
        errors,
    )
    seller_handoff_analysis = _check_list(
        delivery_analysis.get("seller_handoff_analysis"),
        "delivery_analysis.seller_handoff_analysis",
        errors,
    )
    for index, entry in enumerate(seller_handoff_analysis):
        handoff = _check_keys(
            entry,
            SELLER_HANDOFF_KEYS,
            f"delivery_analysis.seller_handoff_analysis[{index}]",
            errors,
        )
        seller_id = handoff.get("seller_id")
        if not isinstance(seller_id, str) or not ENTITY_ID_RE.fullmatch(seller_id):
            errors.append(
                f"delivery_analysis.seller_handoff_analysis[{index}].seller_id "
                "has invalid format"
            )
        _check_timestamp(
            handoff.get("shipping_limit_at"),
            f"delivery_analysis.seller_handoff_analysis[{index}].shipping_limit_at",
            errors,
        )
        _check_number_or_none(
            handoff.get("handoff_variance_hours"),
            f"delivery_analysis.seller_handoff_analysis[{index}].handoff_variance_hours",
            errors,
        )
        if not isinstance(handoff.get("late_handoff"), bool):
            errors.append(
                f"delivery_analysis.seller_handoff_analysis[{index}].late_handoff "
                "must be bool"
            )

    if payment_reconciliation.get("currency") != CURRENCY:
        errors.append("payment_reconciliation.currency must be BRL")
    for key in (
        "item_total_brl",
        "freight_total_brl",
        "expected_total_brl",
        "difference_brl",
    ):
        _check_number_or_none(
            payment_reconciliation.get(key),
            f"payment_reconciliation.{key}",
            errors,
        )
    _check_required_number(
        payment_reconciliation.get("payment_total_brl"),
        "payment_reconciliation.payment_total_brl",
        errors,
    )
    reconciled = payment_reconciliation.get("reconciled")
    if reconciled is not None and not isinstance(reconciled, bool):
        errors.append("payment_reconciliation.reconciled must be bool or null")
    payment_types = _check_list(
        payment_reconciliation.get("payment_types"),
        "payment_reconciliation.payment_types",
        errors,
    )
    _check_string_list(payment_types, "payment_reconciliation.payment_types", errors)

    ranked_cause_codes: list[str] = []
    for index, cause in enumerate(ranked_causes):
        ranked_cause = _check_keys(
            cause,
            RANKED_CAUSE_KEYS,
            f"root_cause_analysis.ranked_causes[{index}]",
            errors,
        )
        cause_code = ranked_cause.get("cause_code")
        if cause_code not in ROOT_CAUSE_CODES:
            errors.append(
                f"root_cause_analysis.ranked_causes[{index}].cause_code invalid: "
                f"{cause_code!r}"
            )
        elif isinstance(cause_code, str):
            ranked_cause_codes.append(cause_code)
        rank = ranked_cause.get("rank")
        if not isinstance(rank, int) or isinstance(rank, bool) or rank < 1:
            errors.append(
                f"root_cause_analysis.ranked_causes[{index}].rank must be positive int"
            )

    responsible_seller_ids: set[str] = set()
    for index, party in enumerate(responsible_parties):
        responsible_party = _check_keys(
            party,
            RESPONSIBLE_PARTY_KEYS,
            f"root_cause_analysis.responsible_parties[{index}]",
            errors,
        )
        party_type = responsible_party.get("party_type")
        party_id = responsible_party.get("party_id")
        if party_type not in ALLOWED_PARTY_TYPES:
            errors.append(
                f"root_cause_analysis.responsible_parties[{index}].party_type invalid: "
                f"{party_type!r}"
            )
        if not isinstance(party_id, str) or not party_id:
            errors.append(
                f"root_cause_analysis.responsible_parties[{index}].party_id "
                "must be non-empty string"
            )
        if party_type == "seller" and isinstance(party_id, str):
            responsible_seller_ids.add(party_id)

    if financial_resolution.get("currency") != CURRENCY:
        errors.append("financial_resolution.currency must be BRL")
    _check_required_number(
        financial_resolution.get("recommended_refund_brl"),
        "financial_resolution.recommended_refund_brl",
        errors,
    )

    for index, action in enumerate(resolution_actions):
        if action not in ALLOWED_ACTIONS:
            errors.append(f"resolution_actions[{index}] invalid: {action!r}")

    evidence_set = set()
    for index, evidence_id in enumerate(evidence_ids):
        if not isinstance(evidence_id, str):
            errors.append(f"evidence_ids[{index}] must be a string")
            continue
        if evidence_id in evidence_set:
            errors.append(f"evidence_ids[{index}] duplicate: {evidence_id!r}")
        evidence_set.add(evidence_id)

        order_match = ORDER_EVIDENCE_RE.fullmatch(evidence_id)
        item_match = ITEM_EVIDENCE_RE.fullmatch(evidence_id)
        payment_match = PAYMENT_EVIDENCE_RE.fullmatch(evidence_id)
        seller_match = SELLER_EVIDENCE_RE.fullmatch(evidence_id)
        policy_match = POLICY_EVIDENCE_RE.fullmatch(evidence_id)

        if order_match:
            order_id = order_match.group(1)
            if order_id not in order_ids:
                errors.append(f"evidence order not in affected entities: {evidence_id}")
            continue
        if item_match:
            scoped_id = f"{item_match.group(1)}:{item_match.group(2)}"
            if scoped_id not in item_ids:
                errors.append(f"evidence item not in affected entities: {evidence_id}")
            continue
        if payment_match:
            scoped_id = f"{payment_match.group(1)}:{payment_match.group(2)}"
            if scoped_id not in payment_ids:
                errors.append(
                    f"evidence payment not in affected entities: {evidence_id}"
                )
            continue
        if seller_match:
            seller_id = seller_match.group(1)
            if seller_id not in responsible_seller_ids:
                errors.append(
                    f"evidence seller is not a responsible seller: {evidence_id}"
                )
            continue
        if policy_match:
            cause_code = policy_match.group(1)
            if cause_code not in ranked_cause_codes:
                errors.append(
                    f"evidence policy not in ranked causes: {evidence_id}"
                )
            continue

        errors.append(f"evidence_ids[{index}] has invalid format: {evidence_id!r}")

    for order_id in order_ids:
        if isinstance(order_id, str) and f"order:{order_id}" not in evidence_set:
            errors.append(f"missing order evidence for {order_id}")
    for item_id in item_ids:
        if isinstance(item_id, str) and f"item:{item_id}" not in evidence_set:
            errors.append(f"missing item evidence for {item_id}")
    for payment_id in payment_ids:
        if isinstance(payment_id, str) and f"payment:{payment_id}" not in evidence_set:
            errors.append(f"missing payment evidence for {payment_id}")
    for seller_id in responsible_seller_ids:
        if f"seller:{seller_id}" not in evidence_set:
            errors.append(f"missing seller evidence for {seller_id}")
    for cause_code in ranked_cause_codes:
        if f"policy:{cause_code}" not in evidence_set:
            errors.append(f"missing policy evidence for {cause_code}")

    return errors
