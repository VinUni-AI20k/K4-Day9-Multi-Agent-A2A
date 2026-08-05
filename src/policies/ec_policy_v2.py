"""Pure decision table for EC_POLICY_V2."""

from __future__ import annotations

from typing import Any

from ..schemas import round_2


class ECPolicyV2:
    ISSUE_TO_CAUSE = {
        "late_delivery_seller": "SELLER_HANDOFF_AFTER_LIMIT",
        "late_delivery_logistics": "CARRIER_DELIVERED_AFTER_ESTIMATE",
        "canceled_order_paid": "ORDER_CANCELED_AFTER_PAYMENT",
        "unavailable_order_paid": "ORDER_UNAVAILABLE_AFTER_PAYMENT",
        "valid_split_payment": "MULTIPLE_PAYMENTS_RECONCILED",
        "unsupported_late_claim": "DELIVERY_WITHIN_ESTIMATE",
    }

    @classmethod
    def evaluate(cls, facts: dict[str, Any]) -> dict[str, Any]:
        order = facts["order_product"]["order"]
        items = facts["order_product"]["items"]
        seller_ids = facts["order_product"]["seller_ids"]
        payments = facts["payment"]["payments"]
        payment = facts["payment"]["analysis"]
        is_late = facts["delivery"]["is_late"]
        late_sellers = facts["delivery"]["analysis"]["late_handoff_seller_ids"]

        primary = cls.primary_issue(
            order, len(payments), payment, is_late, late_sellers
        )
        if primary == "UNMATCHED":
            raise ValueError("Source facts do not match any EC_POLICY_V2 primary issue")

        secondary = cls.secondary_issues(
            len(items), len(seller_ids), len(payments),
            bool(facts["customer"]["repeat_customer"]),
            2 if facts["order_product"]["multiple_categories"] else 0,
        )
        return {
            "primary_issue": primary,
            "secondary_issues": secondary,
            "cause_code": cls.ISSUE_TO_CAUSE[primary],
            "responsible_parties": cls.responsible_parties(primary, late_sellers),
            "recommended_refund_brl": cls.refund(primary, payment),
            "resolution_actions": cls.actions(primary, secondary),
        }

    @staticmethod
    def primary_issue(
        order: dict[str, str], payment_count: int, payment: dict[str, Any],
        is_late: bool, late_sellers: list[str]
    ) -> str:
        paid = payment["payment_total_brl"] > 0
        if order["order_status"] == "canceled" and paid:
            return "canceled_order_paid"
        if order["order_status"] == "unavailable" and paid:
            return "unavailable_order_paid"
        if is_late and late_sellers:
            return "late_delivery_seller"
        if is_late:
            return "late_delivery_logistics"
        if payment_count >= 2 and payment["reconciled"] is True:
            return "valid_split_payment"
        if not is_late and payment["reconciled"] is True:
            return "unsupported_late_claim"
        return "UNMATCHED"

    @staticmethod
    def secondary_issues(
        item_count: int, seller_count: int, payment_count: int,
        repeat_customer: bool, category_count: int
    ) -> list[str]:
        issues: list[str] = []
        if item_count >= 2:
            issues.append("multi_item_order")
        if seller_count >= 2:
            issues.append("multi_seller_order")
        if payment_count >= 2:
            issues.append("split_payment")
        if repeat_customer:
            issues.append("repeat_customer")
        if category_count >= 2:
            issues.append("multiple_categories")
        return issues

    @staticmethod
    def responsible_parties(
        primary: str, late_sellers: list[str]
    ) -> list[dict[str, str]]:
        if primary == "late_delivery_seller":
            return [
                {"party_type": "seller", "party_id": seller_id}
                for seller_id in late_sellers[:3]
            ]
        if primary == "late_delivery_logistics":
            return [{
                "party_type": "logistics_provider",
                "party_id": "LOGISTICS_PROVIDER",
            }]
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            return [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]
        return []

    @staticmethod
    def refund(primary: str, payment: dict[str, Any]) -> float:
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            return round_2(payment["payment_total_brl"])
        if primary in {"late_delivery_seller", "late_delivery_logistics"}:
            return round_2(payment["freight_total_brl"])
        return 0.0

    @staticmethod
    def actions(primary: str, secondary: list[str]) -> list[str]:
        actions = [{
            "canceled_order_paid": "issue_full_refund",
            "unavailable_order_paid": "issue_full_refund",
            "late_delivery_seller": "refund_freight",
            "late_delivery_logistics": "refund_freight",
            "valid_split_payment": "explain_valid_split_payment",
            "unsupported_late_claim": "reject_late_refund",
        }[primary]]
        if primary == "late_delivery_seller":
            actions.append("review_seller_handoff")
        elif primary == "late_delivery_logistics":
            actions.append("review_carrier_delay")
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            actions.append("verify_refund_completion")
        elif primary in {"late_delivery_seller", "late_delivery_logistics"}:
            actions.append("verify_refund_completion")
        if "multi_seller_order" in secondary:
            actions.append("coordinate_multi_seller_case")
        if "split_payment" in secondary and primary != "valid_split_payment":
            actions.append("verify_payment_allocation")
        return actions
