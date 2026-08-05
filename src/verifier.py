"""Independent final-schema and source-evidence verifier."""

from __future__ import annotations

from decimal import Decimal
from math import isfinite
from typing import Any

from pydantic import ValidationError

from .config import RECONCILIATION_TOLERANCE_BRL
from .data_repository import OlistRepository
from .policies.ec_policy_v2 import ECPolicyV2
from .schemas import (
    AgentMessage,
    FinalOutput,
    InvestigationError,
    hours_between,
    parse_timestamp,
    round_2,
    stable_unique,
)


class VerifierAgent:
    name = "verifier_agent"

    REQUIRED_TOP_LEVEL = {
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

    LIMITS = {
        ("affected_entities", "order_ids"): 5,
        ("affected_entities", "item_ids"): 5,
        ("affected_entities", "seller_ids"): 3,
        ("affected_entities", "payment_ids"): 5,
        ("customer_context", "related_order_ids"): 5,
        ("product_context", "product_ids"): 5,
        ("product_context", "category_names"): 5,
        ("root_cause_analysis", "ranked_causes"): 3,
        ("root_cause_analysis", "responsible_parties"): 3,
    }

    def verify(
        self,
        case: dict[str, Any],
        output: dict[str, Any],
        repo: OlistRepository,
    ) -> AgentMessage:
        try:
            output = FinalOutput.model_validate(output).model_dump(mode="json")
        except ValidationError as exc:
            raise InvestigationError(
                f"{case.get('case_id', '<unknown>')} schema validation failed: {exc}"
            ) from exc
        errors: list[str] = []
        case_id = case["case_id"]
        order_id = case["customer_request"]["claimed_order_id"]
        order = repo.order(order_id)
        items = repo.items(order_id)
        payments = sorted(
            repo.payments(order_id), key=lambda row: int(row["payment_sequential"])
        )

        self._check(
            set(output) == self.REQUIRED_TOP_LEVEL,
            "top-level schema fields are missing or unexpected",
            errors,
        )
        self._check(output.get("case_id") == case_id, "case_id mismatch", errors)
        self._check(
            output.get("affected_entities", {}).get("order_ids") == [order_id],
            "affected order must be exactly the claimed order",
            errors,
        )
        for path, limit in self.LIMITS.items():
            value = output.get(path[0], {}).get(path[1])
            self._check(isinstance(value, list), f"{'.'.join(path)} must be an array", errors)
            if isinstance(value, list):
                self._check(len(value) <= limit, f"{'.'.join(path)} exceeds {limit}", errors)
        self._check(len(output.get("evidence_ids", [])) <= 20, "too many evidence IDs", errors)
        self._check(
            len(output.get("resolution_actions", [])) <= 5,
            "too many resolution actions",
            errors,
        )

        confidence = output.get("case_assessment", {}).get("confidence")
        self._check(
            isinstance(confidence, (int, float))
            and isfinite(float(confidence))
            and 0 <= float(confidence) <= 1,
            "confidence must be finite and in [0, 1]",
            errors,
        )

        valid_item_ids = {
            f"{order_id}:{row['order_item_id']}" for row in items
        }
        valid_payment_ids = {
            f"{order_id}:{row['payment_sequential']}" for row in payments
        }
        expected_item_ids = [
            f"{order_id}:{row['order_item_id']}" for row in items[:5]
        ]
        expected_payment_ids = [
            f"{order_id}:{row['payment_sequential']}" for row in payments[:5]
        ]
        expected_seller_ids = stable_unique([row["seller_id"] for row in items], 3)
        self._check(
            output["affected_entities"]["item_ids"] == expected_item_ids,
            "affected item IDs are incomplete or out of source order",
            errors,
        )
        self._check(
            output["affected_entities"]["payment_ids"] == expected_payment_ids,
            "affected payment IDs are incomplete or out of source order",
            errors,
        )
        self._check(
            output["affected_entities"]["seller_ids"] == expected_seller_ids,
            "affected seller IDs are incomplete or out of source order",
            errors,
        )
        self._check(
            set(output["affected_entities"]["item_ids"]).issubset(valid_item_ids),
            "affected item ID does not exist",
            errors,
        )
        self._check(
            set(output["affected_entities"]["payment_ids"]).issubset(valid_payment_ids),
            "affected payment ID does not exist",
            errors,
        )
        self._check(
            set(output["affected_entities"]["seller_ids"]).issubset(
                {row["seller_id"] for row in items}
            ),
            "affected seller is not on the order",
            errors,
        )

        reconciliation = output["payment_reconciliation"]
        if not items:
            for field in ("expected_total_brl", "difference_brl", "reconciled"):
                self._check(reconciliation[field] is None, f"{field} must be null", errors)
            self._check(
                output["affected_entities"]["item_ids"] == []
                and output["affected_entities"]["seller_ids"] == []
                and output["product_context"]["product_ids"] == []
                and output["product_context"]["category_names"] == []
                and output["delivery_analysis"]["seller_handoff_analysis"] == [],
                "no-item order must have empty item/seller/product/category/handoff arrays",
                errors,
            )

        self._verify_product_context(case, output, items, repo, errors)
        self._verify_payment(output, items, payments, errors)
        expected_delivery, is_late = self._expected_delivery(order, items)
        self._check(
            output["delivery_analysis"] == expected_delivery,
            "delivery analysis does not match source calculations",
            errors,
        )

        primary = output["case_assessment"]["primary_issue"]
        expected_primary = self._expected_primary(
            order,
            len(payments),
            output["payment_reconciliation"],
            is_late,
            expected_delivery["late_handoff_seller_ids"],
        )
        self._check(primary == expected_primary, "primary issue violates policy priority", errors)

        customer = repo.customer(order["customer_id"])
        expected_related = []
        if case["investigation_scope"]["include_customer_history"]:
            expected_related = [
                candidate
                for candidate in repo.customer_order_ids(customer["customer_unique_id"])
                if candidate != order_id
            ][:5]
        self._check(
            output["customer_context"]
            == {
                "customer_unique_id": customer["customer_unique_id"],
                "related_order_ids": expected_related,
            },
            "customer context is incomplete or out of source order",
            errors,
        )

        category_names = output["product_context"]["category_names"]
        expected_secondary: list[str] = []
        if len(items) >= 2:
            expected_secondary.append("multi_item_order")
        if len(stable_unique([row["seller_id"] for row in items])) >= 2:
            expected_secondary.append("multi_seller_order")
        if len(payments) >= 2:
            expected_secondary.append("split_payment")
        if expected_related:
            expected_secondary.append("repeat_customer")
        if len(category_names) >= 2:
            expected_secondary.append("multiple_categories")
        self._check(
            output["case_assessment"]["secondary_issues"] == expected_secondary,
            "secondary issues are incomplete or out of policy order",
            errors,
        )

        causes = output["root_cause_analysis"]["ranked_causes"]
        expected_cause = ECPolicyV2.ISSUE_TO_CAUSE.get(primary)
        self._check(
            causes == [{"cause_code": expected_cause, "rank": 1}],
            "root cause does not correspond to primary issue",
            errors,
        )
        expected_parties = ECPolicyV2.responsible_parties(
            primary, expected_delivery["late_handoff_seller_ids"]
        )
        self._check(
            output["root_cause_analysis"]["responsible_parties"] == expected_parties,
            "responsible parties do not match the primary issue",
            errors,
        )
        expected_evidence = [f"order:{order_id}"]
        expected_evidence.extend(
            f"item:{value}" for value in output["affected_entities"]["item_ids"]
        )
        expected_evidence.extend(
            f"payment:{value}" for value in output["affected_entities"]["payment_ids"]
        )
        expected_evidence.extend(
            f"seller:{row['party_id']}"
            for row in output["root_cause_analysis"]["responsible_parties"]
            if row["party_type"] == "seller"
        )
        expected_evidence.append(f"policy:{expected_cause}")
        self._check(
            output["evidence_ids"] == expected_evidence,
            "evidence IDs are incomplete, unverified, or out of order",
            errors,
        )
        self._check(
            len(output["evidence_ids"]) == len(set(output["evidence_ids"])),
            "evidence IDs must not contain duplicates",
            errors,
        )

        refund = output["financial_resolution"]["recommended_refund_brl"]
        expected_refund = 0.0
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            expected_refund = reconciliation["payment_total_brl"]
        elif primary in {"late_delivery_seller", "late_delivery_logistics"}:
            expected_refund = reconciliation["freight_total_brl"]
        self._check(refund == expected_refund, "refund does not match policy", errors)
        self._check(
            output["case_assessment"]["case_status"]
            == ("action_required" if refund > 0 else "no_action"),
            "case_status does not match refund",
            errors,
        )
        self._check(
            output["delivery_analysis"]["delivered_at"]
            == (order["order_delivered_customer_date"] or None),
            "delivered_at differs from source",
            errors,
        )
        self._check(
            output["delivery_analysis"]["estimated_delivery_at"]
            == (order["order_estimated_delivery_date"] or None),
            "estimated_delivery_at differs from source",
            errors,
        )
        self._check(
            output["delivery_analysis"]["carrier_handoff_at"]
            == (order["order_delivered_carrier_date"] or None),
            "carrier_handoff_at differs from source",
            errors,
        )
        self._check(
            output["resolution_actions"] == ECPolicyV2.actions(primary, expected_secondary),
            "resolution actions are incomplete or out of policy order",
            errors,
        )

        if errors:
            raise InvestigationError(f"{case_id} verification failed: {'; '.join(errors)}")
        return AgentMessage(
            case_id=case_id,
            sender=self.name,
            recipient="coordinator_agent",
            kind="verification_result",
            payload={"valid": True, "error_count": 0},
        )

    @classmethod
    def _verify_product_context(
        cls,
        case: dict[str, Any],
        output: dict[str, Any],
        items: list[dict[str, str]],
        repo: OlistRepository,
        errors: list[str],
    ) -> None:
        product_ids = stable_unique([row["product_id"] for row in items])
        categories = stable_unique(
            [
                (repo.product(product_id) or {}).get("product_category_name", "")
                for product_id in product_ids
            ]
        )
        include_context = case["investigation_scope"]["include_product_context"]
        expected = {
            "product_ids": product_ids[:5] if include_context else [],
            "category_names": categories[:5] if include_context else [],
        }
        cls._check(
            output["product_context"] == expected,
            "product context is incomplete or out of source order",
            errors,
        )

    @classmethod
    def _verify_payment(
        cls,
        output: dict[str, Any],
        items: list[dict[str, str]],
        payments: list[dict[str, str]],
        errors: list[str],
    ) -> None:
        item_total = sum((Decimal(row["price"]) for row in items), Decimal("0"))
        freight_total = sum(
            (Decimal(row["freight_value"]) for row in items), Decimal("0")
        )
        payment_total = sum(
            (Decimal(row["payment_value"]) for row in payments), Decimal("0")
        )
        if items:
            expected_total: float | None = round_2(item_total + freight_total)
            difference: float | None = round_2(payment_total - item_total - freight_total)
            reconciled: bool | None = (
                abs(payment_total - item_total - freight_total)
                <= Decimal(RECONCILIATION_TOLERANCE_BRL)
            )
        else:
            expected_total = None
            difference = None
            reconciled = None
        expected = {
            "currency": "BRL",
            "item_total_brl": round_2(item_total),
            "freight_total_brl": round_2(freight_total),
            "expected_total_brl": expected_total,
            "payment_total_brl": round_2(payment_total),
            "difference_brl": difference,
            "reconciled": reconciled,
            "payment_types": stable_unique([row["payment_type"] for row in payments]),
        }
        cls._check(
            output["payment_reconciliation"] == expected,
            "payment reconciliation does not match source calculations",
            errors,
        )

    @staticmethod
    def _expected_delivery(
        order: dict[str, str], items: list[dict[str, str]]
    ) -> tuple[dict[str, Any], bool]:
        handoff = order["order_delivered_carrier_date"] or None
        limits: dict[str, str] = {}
        for row in items:
            seller_id = row["seller_id"]
            limit = row["shipping_limit_date"]
            if limit and (seller_id not in limits or limit < limits[seller_id]):
                limits[seller_id] = limit
        seller_analysis = []
        for seller_id in stable_unique([row["seller_id"] for row in items]):
            limit = limits.get(seller_id) or None
            variance = hours_between(handoff, limit)
            seller_analysis.append(
                {
                    "seller_id": seller_id,
                    "shipping_limit_at": limit,
                    "handoff_variance_hours": variance,
                    "late_handoff": variance is not None and variance > 0,
                }
            )
        delivered = order["order_delivered_customer_date"] or None
        estimated = order["order_estimated_delivery_date"] or None
        is_late = bool(
            parse_timestamp(delivered)
            and parse_timestamp(estimated)
            and parse_timestamp(delivered) > parse_timestamp(estimated)
        )
        return (
            {
                "delivered_at": delivered,
                "estimated_delivery_at": estimated,
                "carrier_handoff_at": handoff,
                "delivery_variance_hours": hours_between(delivered, estimated),
                "seller_handoff_analysis": seller_analysis,
                "late_handoff_seller_ids": [
                    row["seller_id"] for row in seller_analysis if row["late_handoff"]
                ],
            },
            is_late,
        )

    @staticmethod
    def _expected_primary(
        order: dict[str, str],
        payment_count: int,
        reconciliation: dict[str, Any],
        is_late: bool,
        late_sellers: list[str],
    ) -> str:
        paid = reconciliation["payment_total_brl"] > 0
        if order["order_status"] == "canceled" and paid:
            return "canceled_order_paid"
        if order["order_status"] == "unavailable" and paid:
            return "unavailable_order_paid"
        if is_late and late_sellers:
            return "late_delivery_seller"
        if is_late:
            return "late_delivery_logistics"
        if payment_count >= 2 and reconciliation["reconciled"] is True:
            return "valid_split_payment"
        if not is_late and reconciliation["reconciled"] is True:
            return "unsupported_late_claim"
        return "UNMATCHED"

    @staticmethod
    def _check(condition: bool, message: str, errors: list[str]) -> None:
        if not condition:
            errors.append(message)
