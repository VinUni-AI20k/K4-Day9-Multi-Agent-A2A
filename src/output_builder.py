"""Build the public output schema from verified facts and a policy decision."""

from __future__ import annotations

from typing import Any

from .config import ARRAY_LIMITS
from .schemas import FinalOutput


class OutputBuilder:
    def build(
        self, case_id: str, facts: dict[str, Any], decision: dict[str, Any]
    ) -> dict[str, Any]:
        order = facts["order_product"]["order"]
        items = facts["order_product"]["items"]
        seller_ids = facts["order_product"]["seller_ids"]
        product_ids = facts["order_product"]["product_ids"]
        categories = facts["order_product"]["category_names"]
        payments = facts["payment"]["payments"]
        order_id = order["order_id"]

        affected_items = [
            f"{order_id}:{item['order_item_id']}"
            for item in items[: ARRAY_LIMITS["item_ids"]]
        ]
        affected_payments = [
            f"{order_id}:{row['payment_sequential']}"
            for row in payments[: ARRAY_LIMITS["payment_ids"]]
        ]
        evidence = [f"order:{order_id}"]
        evidence.extend(f"item:{value}" for value in affected_items)
        evidence.extend(f"payment:{value}" for value in affected_payments)
        evidence.extend(
            f"seller:{party['party_id']}"
            for party in decision["responsible_parties"]
            if party["party_type"] == "seller"
        )
        evidence.append(f"policy:{decision['cause_code']}")

        refund = decision["recommended_refund_brl"]
        candidate = {
            "case_id": case_id,
            "case_assessment": {
                "primary_issue": decision["primary_issue"],
                "secondary_issues": decision["secondary_issues"],
                "case_status": "action_required" if refund > 0 else "no_action",
                "confidence": 1.0,
            },
            "affected_entities": {
                "order_ids": [order_id],
                "item_ids": affected_items,
                "seller_ids": seller_ids[: ARRAY_LIMITS["seller_ids"]],
                "payment_ids": affected_payments,
            },
            "customer_context": {
                "customer_unique_id": facts["customer"]["customer_unique_id"],
                "related_order_ids": facts["customer"]["related_order_ids"],
            },
            "product_context": {
                "product_ids": product_ids[: ARRAY_LIMITS["product_ids"]],
                "category_names": categories[: ARRAY_LIMITS["category_names"]],
            },
            "delivery_analysis": facts["delivery"]["analysis"],
            "payment_reconciliation": facts["payment"]["analysis"],
            "root_cause_analysis": {
                "ranked_causes": [{"cause_code": decision["cause_code"], "rank": 1}],
                "responsible_parties": decision["responsible_parties"][
                    : ARRAY_LIMITS["responsible_parties"]
                ],
            },
            "evidence_ids": evidence[: ARRAY_LIMITS["evidence_ids"]],
            "financial_resolution": {
                "currency": "BRL",
                "recommended_refund_brl": refund,
            },
            "resolution_actions": decision["resolution_actions"][
                : ARRAY_LIMITS["resolution_actions"]
            ],
        }
        return FinalOutput.model_validate(candidate).model_dump(mode="json")
