"""Verifier agent (seat M2) -- the adversarial gate before anything is written.

Written by a different seat than the policy engine on purpose: the component
that checks a decision should not be the component that made it.

The verifier does not trust the agents.  For G10 it walks back to the CSV rows
and recomputes the money and the delivery variance itself; if the independent
figure disagrees with the submitted one, the case fails.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from src.config import LIMITS
from src.contracts import (
    EVIDENCE_ID_PATTERN,
    TIMESTAMP_PATTERN,
    CaseOutput,
)
from src.trace import NullTrace

EVIDENCE_RE = re.compile(EVIDENCE_ID_PATTERN)
TIMESTAMP_RE = re.compile(TIMESTAMP_PATTERN)
CASE_ID_RE = re.compile(r"^EC_\d{3}$")

PRIMARY_ISSUES = {
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
}
SECONDARY_ORDER = [
    "multi_item_order",
    "multi_seller_order",
    "split_payment",
    "repeat_customer",
    "multiple_categories",
]
ACTION_ORDER = [
    "issue_full_refund",
    "refund_freight",
    "explain_valid_split_payment",
    "reject_late_refund",
    "review_seller_handoff",
    "review_carrier_delay",
    "verify_refund_completion",
    "coordinate_multi_seller_case",
    "verify_payment_allocation",
]
MAIN_ACTIONS = {
    "canceled_order_paid": "issue_full_refund",
    "unavailable_order_paid": "issue_full_refund",
    "late_delivery_seller": "refund_freight",
    "late_delivery_logistics": "refund_freight",
    "valid_split_payment": "explain_valid_split_payment",
    "unsupported_late_claim": "reject_late_refund",
}
CAUSE_FOR_PRIMARY = {
    "canceled_order_paid": "ORDER_CANCELED_AFTER_PAYMENT",
    "unavailable_order_paid": "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "late_delivery_seller": "SELLER_HANDOFF_AFTER_LIMIT",
    "late_delivery_logistics": "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "valid_split_payment": "MULTIPLE_PAYMENTS_RECONCILED",
    "unsupported_late_claim": "DELIVERY_WITHIN_ESTIMATE",
}
# README section 4 names exactly these three. item_total_brl and
# freight_total_brl are sums over an empty list and stay 0.0.
NULLABLE_WHEN_NO_ITEMS = [
    "expected_total_brl",
    "difference_brl",
    "reconciled",
]


class VerifierAgent:
    """Runs gates G1-G11 and reports structured, ownable error codes."""

    name = "verifier_agent"

    def __init__(self, store: Any | None = None, trace: Any | None = None, llm: Any | None = None) -> None:
        self.store = store
        self.trace = trace or NullTrace()
        self.llm = llm

    def run(self, case_id: str, payload: dict, bundle: Any, handoffs: list | None = None) -> list[str]:
        errors: list[str] = []
        errors += self._g1_schema(payload)
        # G1 failing must not hide the other gates: a single bad string would
        # otherwise mask every remaining diagnostic. Only a structurally broken
        # payload (missing blocks) stops the rest, since those would KeyError.
        if self._has_structure(payload):
            errors += self._g2_enums(payload)
            errors += self._g3_limits(payload)
            errors += self._g4_evidence_exists(payload, bundle)
            errors += self._g5_evidence_format(payload)
            errors += self._g6_rounding(payload)
            errors += self._g7_null_consistency(payload, bundle)
            errors += self._g8_cross_field(payload, bundle)
            errors += self._g9_ordering(payload)
            errors += self._g10_recompute(payload, bundle)
        errors += self._g11_handoffs(case_id, handoffs or [])

        # A model supplies an independent semantic opinion after the hard gates.
        # Its findings are advisory: only reproducible G1-G11 errors may block a
        # case or mutate the submitted JSON.
        review = self._semantic_review(case_id, payload, bundle, handoffs or [], errors)

        event = "verify_fail" if errors else "verify_pass"
        self.trace.emit(
            event,
            case_id=case_id,
            from_agent=self.name,
            missing_or_conflicting=errors or None,
            facts={
                "gate_errors": len(errors),
                "semantic_agree": review.agree,
                "semantic_checks": review.checks_run,
                "semantic_note": review.note or None,
            },
            advisory_conflicts=review.conflicts or None,
            backend=review.backend,
            tokens_in=review.tokens_in or None,
            tokens_out=review.tokens_out or None,
        )
        return errors

    def _semantic_review(
        self, case_id: str, payload: dict, bundle: Any, handoffs: list, hard_gate_errors: list[str]
    ) -> Any:
        from src.llm import ReviewResult

        if self.llm is None:
            return ReviewResult(backend="disabled")
        try:
            return self.llm.review(
                agent=self.name,
                question="Kiểm tra ngữ nghĩa liên miền và độ đầy đủ của phương án xử lý.",
                facts=payload,
                raw={
                    "order_id": bundle.order_id,
                    "order_found": bundle.found,
                    "deterministic_verification": "G1-G11 completed",
                    "hard_gate_errors": hard_gate_errors,
                    "handoffs": [
                        handoff.model_dump() if hasattr(handoff, "model_dump") else dict(handoff)
                        for handoff in handoffs
                    ],
                },
            )
        except Exception as exc:
            if getattr(self.llm, "require_remote", False):
                raise
            self.trace.emit("error", case_id=case_id, from_agent=self.name, error=str(exc)[:200])
            return ReviewResult(backend="error")

    @staticmethod
    def _has_structure(payload: dict) -> bool:
        required = (
            "case_id", "case_assessment", "affected_entities", "customer_context",
            "product_context", "delivery_analysis", "payment_reconciliation",
            "root_cause_analysis", "evidence_ids", "financial_resolution", "resolution_actions",
        )
        return isinstance(payload, dict) and all(key in payload for key in required)

    # -- G1 ---------------------------------------------------------------
    def _g1_schema(self, payload: dict) -> list[str]:
        try:
            CaseOutput.model_validate(payload)
            return []
        except Exception as exc:
            return [f"G1_SCHEMA: {str(exc)[:300]}"]

    # -- G2 ---------------------------------------------------------------
    def _g2_enums(self, payload: dict) -> list[str]:
        errors = []
        assessment = payload["case_assessment"]
        if assessment["primary_issue"] not in PRIMARY_ISSUES:
            errors.append(f"G2_ENUM_PRIMARY: {assessment['primary_issue']}")
        for issue in assessment["secondary_issues"]:
            if issue not in SECONDARY_ORDER:
                errors.append(f"G2_ENUM_SECONDARY: {issue}")
        if assessment["case_status"] not in {"action_required", "no_action"}:
            errors.append(f"G2_ENUM_STATUS: {assessment['case_status']}")
        for action in payload["resolution_actions"]:
            if action not in ACTION_ORDER:
                errors.append(f"G2_ENUM_ACTION: {action}")
        return errors

    # -- G3 ---------------------------------------------------------------
    def _g3_limits(self, payload: dict) -> list[str]:
        checks = {
            "ORDER": (payload["affected_entities"]["order_ids"], LIMITS["order_ids"]),
            "ITEM": (payload["affected_entities"]["item_ids"], LIMITS["item_ids"]),
            "SELLER": (payload["affected_entities"]["seller_ids"], LIMITS["seller_ids"]),
            "PAYMENT": (payload["affected_entities"]["payment_ids"], LIMITS["payment_ids"]),
            "RELATED": (payload["customer_context"]["related_order_ids"], LIMITS["related_order_ids"]),
            "PRODUCT": (payload["product_context"]["product_ids"], LIMITS["product_ids"]),
            "CATEGORY": (payload["product_context"]["category_names"], LIMITS["category_names"]),
            "CAUSE": (payload["root_cause_analysis"]["ranked_causes"], LIMITS["ranked_causes"]),
            "PARTY": (payload["root_cause_analysis"]["responsible_parties"], LIMITS["responsible_parties"]),
            "EVIDENCE": (payload["evidence_ids"], LIMITS["evidence_ids"]),
            "ACTION": (payload["resolution_actions"], LIMITS["resolution_actions"]),
        }
        return [
            f"G3_ARRAY_LIMIT_{label}: {len(values)} > {limit}"
            for label, (values, limit) in checks.items()
            if len(values) > limit
        ]

    # -- G4 ---------------------------------------------------------------
    def _g4_evidence_exists(self, payload: dict, bundle: Any) -> list[str]:
        if self.store is None:
            return []
        errors = []
        for evidence in payload["evidence_ids"]:
            parts = evidence.split(":")
            kind = parts[0]
            if kind == "order" and parts[1] not in self.store.orders:
                errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
            elif kind == "item" and not self.store.has_item(parts[1], int(parts[2])):
                errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
            elif kind == "payment" and not self.store.has_payment(parts[1], int(parts[2])):
                errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
            elif kind == "seller" and not self.store.has_seller(parts[1]):
                errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
        return errors

    # -- G5 ---------------------------------------------------------------
    def _g5_evidence_format(self, payload: dict) -> list[str]:
        return [
            f"G5_EVIDENCE_FORMAT: {evidence}"
            for evidence in payload["evidence_ids"]
            if not EVIDENCE_RE.match(evidence)
        ]

    # -- G6 ---------------------------------------------------------------
    def _g6_rounding(self, payload: dict) -> list[str]:
        errors = []
        candidates: list[tuple[str, Any]] = [
            ("financial_resolution.recommended_refund_brl", payload["financial_resolution"]["recommended_refund_brl"]),
            ("case_assessment.confidence", payload["case_assessment"]["confidence"]),
            ("delivery_analysis.delivery_variance_hours", payload["delivery_analysis"]["delivery_variance_hours"]),
        ]
        for key in ("item_total_brl", "freight_total_brl", "expected_total_brl", "payment_total_brl", "difference_brl"):
            candidates.append((f"payment_reconciliation.{key}", payload["payment_reconciliation"][key]))
        for entry in payload["delivery_analysis"]["seller_handoff_analysis"]:
            candidates.append(("seller_handoff_analysis.handoff_variance_hours", entry["handoff_variance_hours"]))
        for label, value in candidates:
            if isinstance(value, float) and round(value, 2) != value:
                errors.append(f"G6_ROUNDING: {label}={value}")
        return errors

    # -- G7 ---------------------------------------------------------------
    def _g7_null_consistency(self, payload: dict, bundle: Any) -> list[str]:
        errors = []
        has_items = bool(getattr(bundle, "items", []))
        recon = payload["payment_reconciliation"]
        for field in NULLABLE_WHEN_NO_ITEMS:
            value = recon[field]
            if not has_items and value is not None:
                errors.append(f"G7_NULL_MISMATCH_{field.upper()}: expected null, got {value}")
            if has_items and value is None:
                errors.append(f"G7_NULL_MISMATCH_{field.upper()}: expected a value, got null")
        if not has_items:
            empty_required = {
                "affected_entities.item_ids": payload["affected_entities"]["item_ids"],
                "affected_entities.seller_ids": payload["affected_entities"]["seller_ids"],
                "product_context.product_ids": payload["product_context"]["product_ids"],
                "product_context.category_names": payload["product_context"]["category_names"],
                "delivery.seller_handoff_analysis": payload["delivery_analysis"]["seller_handoff_analysis"],
                "delivery.late_handoff_seller_ids": payload["delivery_analysis"]["late_handoff_seller_ids"],
            }
            errors += [f"G7_NULL_MISMATCH_EMPTY: {label} must be []" for label, value in empty_required.items() if value]
        return errors

    # -- G8 ---------------------------------------------------------------
    def _g8_cross_field(self, payload: dict, bundle: Any) -> list[str]:
        errors = []
        assessment = payload["case_assessment"]
        refund = payload["financial_resolution"]["recommended_refund_brl"]
        primary = assessment["primary_issue"]

        expected_status = "action_required" if refund > 0 else "no_action"
        if assessment["case_status"] != expected_status:
            errors.append(f"G8_STATUS_REFUND_MISMATCH: refund={refund} but status={assessment['case_status']}")

        recon = payload["payment_reconciliation"]
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            if round(refund, 2) != round(recon["payment_total_brl"], 2):
                errors.append(f"G8_REFUND_VALUE: expected payment_total {recon['payment_total_brl']}, got {refund}")
        elif primary in {"late_delivery_seller", "late_delivery_logistics"}:
            expected = recon["freight_total_brl"] or 0.0
            if round(refund, 2) != round(expected, 2):
                errors.append(f"G8_REFUND_VALUE: expected freight_total {expected}, got {refund}")
        elif round(refund, 2) != 0.0:
            errors.append(f"G8_REFUND_VALUE: expected 0 for {primary}, got {refund}")

        siblings = set(payload["customer_context"]["related_order_ids"])
        leaked = siblings.intersection(payload["affected_entities"]["order_ids"])
        if leaked:
            errors.append(f"G8_HISTORY_IN_AFFECTED: {sorted(leaked)}")
        for evidence in payload["evidence_ids"]:
            if evidence.startswith("order:") and evidence.split(":", 1)[1] in siblings:
                errors.append(f"G8_HISTORY_IN_AFFECTED: evidence {evidence}")

        confidence = assessment["confidence"]
        if not 0.0 <= confidence <= 1.0:
            errors.append(f"G8_CONFIDENCE_RANGE: {confidence}")

        parties = payload["root_cause_analysis"]["responsible_parties"]
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            if parties != [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]:
                errors.append("G8_PARTY_MISMATCH: expected platform/OLIST_PLATFORM")
        elif primary == "late_delivery_logistics":
            if parties != [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}]:
                errors.append("G8_PARTY_MISMATCH: expected logistics_provider/LOGISTICS_PROVIDER")
        elif primary == "late_delivery_seller":
            late_ids = payload["delivery_analysis"]["late_handoff_seller_ids"]
            if [p["party_id"] for p in parties] != late_ids[:3]:
                errors.append("G8_PARTY_MISMATCH: responsible sellers must match late_handoff_seller_ids")
        elif parties:
            errors.append(f"G8_PARTY_MISMATCH: {primary} must have no responsible party")
        return errors

    # -- G9 ---------------------------------------------------------------
    def _g9_ordering(self, payload: dict) -> list[str]:
        errors = []
        secondary = payload["case_assessment"]["secondary_issues"]
        expected = [issue for issue in SECONDARY_ORDER if issue in secondary]
        if secondary != expected:
            errors.append(f"G9_ORDER_SECONDARY: {secondary} != {expected}")

        actions = payload["resolution_actions"]
        primary = payload["case_assessment"]["primary_issue"]
        if actions and actions[0] != MAIN_ACTIONS[primary]:
            errors.append(f"G9_ORDER_ACTION: first action must be {MAIN_ACTIONS[primary]}, got {actions[0]}")
        ranks = [ACTION_ORDER.index(a) for a in actions[1:] if a in ACTION_ORDER]
        if ranks != sorted(ranks):
            errors.append(f"G9_ORDER_ACTION: follow-up actions out of order {actions}")

        causes = payload["root_cause_analysis"]["ranked_causes"]
        for index, cause in enumerate(causes):
            if cause["rank"] != index + 1:
                errors.append(f"G9_RANK_SEQUENCE: {cause}")
        if causes and causes[0]["cause_code"] != CAUSE_FOR_PRIMARY[primary]:
            errors.append(f"G9_CAUSE_MISMATCH: {causes[0]['cause_code']} for {primary}")

        delivery = payload["delivery_analysis"]
        for key in ("delivered_at", "estimated_delivery_at", "carrier_handoff_at"):
            value = delivery[key]
            if value is not None and not TIMESTAMP_RE.match(value):
                errors.append(f"G9_TIMESTAMP_FORMAT: {key}={value}")
        for entry in delivery["seller_handoff_analysis"]:
            value = entry["shipping_limit_at"]
            if value is not None and not TIMESTAMP_RE.match(value):
                errors.append(f"G9_TIMESTAMP_FORMAT: shipping_limit_at={value}")
        return errors

    # -- G10 --------------------------------------------------------------
    def _g10_recompute(self, payload: dict, bundle: Any) -> list[str]:
        """Independently re-derive the headline numbers straight from the rows."""
        if bundle is None or not getattr(bundle, "found", False):
            return []
        errors = []
        recon = payload["payment_reconciliation"]

        payment_total = round(sum(row.payment_value for row in bundle.payments), 2)
        if round(recon["payment_total_brl"], 2) != payment_total:
            errors.append(f"G10_RECOMPUTE_PAYMENT: {recon['payment_total_brl']} != {payment_total}")

        if bundle.items:
            freight = round(sum(item.freight_value for item in bundle.items), 2)
            price = round(sum(item.price for item in bundle.items), 2)
            if round(recon["freight_total_brl"], 2) != freight:
                errors.append(f"G10_RECOMPUTE_FREIGHT: {recon['freight_total_brl']} != {freight}")
            if round(recon["item_total_brl"], 2) != price:
                errors.append(f"G10_RECOMPUTE_ITEM: {recon['item_total_brl']} != {price}")

        order = bundle.order
        if order is not None:
            variance = _variance(order.order_delivered_customer_date, order.order_estimated_delivery_date)
            if payload["delivery_analysis"]["delivery_variance_hours"] != variance:
                errors.append(
                    f"G10_RECOMPUTE_VARIANCE: {payload['delivery_analysis']['delivery_variance_hours']} != {variance}"
                )
        return errors

    # -- G11 --------------------------------------------------------------
    def _g11_handoffs(self, case_id: str, handoffs: list) -> list[str]:
        errors = []
        if not CASE_ID_RE.match(case_id):
            errors.append(f"G11_TICKET_ID: case_id {case_id} is not EC_XXX")
        for handoff in handoffs:
            ticket = getattr(handoff, "ticket_id", None)
            if ticket != case_id:
                errors.append(f"G11_TICKET_ID: handoff carries {ticket}, expected {case_id}")
        return errors


def _variance(later: str | None, earlier: str | None) -> float | None:
    if not later or not earlier:
        return None
    try:
        a = datetime.strptime(later, "%Y-%m-%d %H:%M:%S")
        b = datetime.strptime(earlier, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return round((a - b).total_seconds() / 3600.0, 2)
