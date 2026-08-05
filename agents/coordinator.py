"""
agents/coordinator.py  (revised — genuine multi-agent orchestrator)
─────────────────────────────────────────────────────────────────
ROLE: Case Manager / Dispatcher
NOTE: 2-second inter-agent delay prevents Groq 429 rate limiting.
─────────────────────────────────────────────────────────────────
Persona: Quản lý Ca trực — tiếp nhận khiếu nại, phân công điều tra
         cho 4 chuyên gia, tổng hợp kết quả và bàn giao cho
         Chief Adjudicator, sau đó kiểm soát chất lượng cuối cùng.

Luồng handoff:
  INPUT
    → [Coordinator] fetch data
    → [Customer Agent]     LLM → customer_report
    → [Order Audit Agent]  LLM → order_report
    → [Billing Agent]      LLM → billing_report
    → [Logistics Agent]    LLM → logistics_report
    → [Policy Adjudicator] LLM (nhận 4 reports) → policy_decision
    → [Verifier]           Python → final validated JSON
  OUTPUT
"""
from __future__ import annotations
import json, time
from datetime import datetime, timezone

import time as _time
from core.data_fetcher        import DataFetcher
from agents.customer_agent    import CustomerAgent
from agents.order_audit_agent import OrderAuditAgent
from agents.billing_agent     import BillingAgent
from agents.logistics_agent   import LogisticsAgent
from agents.policy_adjudicator import PolicyAdjudicator
from agents.verifier          import Verifier


class CoordinatorAgent:
    """
    Orchestrates the full 5-agent investigation pipeline.
    Each agent call is traced for audit purposes.
    """

    def __init__(self, data_fetcher: DataFetcher):
        self.fetcher     = data_fetcher
        self.customer    = CustomerAgent()
        self.order_audit = OrderAuditAgent()
        self.billing     = BillingAgent()
        self.logistics   = LogisticsAgent()
        self.policy      = PolicyAdjudicator()
        self.verifier    = Verifier()

    def process_case(self, case_input: dict) -> tuple[dict, list]:
        """
        Returns (output_json, trace_entries).
        trace_entries is a list of dicts for trace.jsonl.
        """
        case_id  = case_input.get("case_id", "UNKNOWN")
        order_id = case_input["customer_request"]["claimed_order_id"]
        trace: list[dict] = []          # accumulates all agent trace entries

        # ── 0. Fetch raw data ─────────────────────────────────────────
        raw = self.fetcher.fetch_case_data(order_id)
        if raw is None:
            return self._order_not_found(case_id, order_id), trace

        order    = raw["order"]
        items    = raw["items"]
        payments = raw["payments"]

        # ── 1. Customer Relations Officer ──────────────────────────────
        customer_report = self.customer.run(raw, trace)
        _time.sleep(2)  # pace between agents to avoid 429

        # ── 2. Order Audit Specialist ──────────────────────────────────
        order_report = self.order_audit.run(raw, trace)
        _time.sleep(2)

        # ── 3. Billing Auditor ─────────────────────────────────────────
        billing_report = self.billing.run(raw, trace)
        _time.sleep(2)

        # ── 4. Logistics Investigation Specialist ──────────────────────
        logistics_report = self.logistics.run(raw, trace)
        _time.sleep(2)

        # ── 5. Chief Claims Adjudicator (receives all 4 reports) ───────
        policy_decision = self.policy.run(
            order=order,
            items=items,
            payments=payments,
            customer_report=customer_report,
            order_report=order_report,
            billing_report=billing_report,
            logistics_report=logistics_report,
            trace=trace,
        )

        # ── 6. Assemble output JSON ────────────────────────────────────
        raw_output = {
            "case_id": case_id,
            "case_assessment": {
                "primary_issue":    policy_decision["primary_issue"],
                "secondary_issues": policy_decision["secondary_issues"],
                "case_status":      policy_decision["case_status"],
                "confidence":       policy_decision["confidence"],
            },
            "affected_entities": {
                "order_ids":   [order_id],
                "item_ids":    order_report["item_ids"][:5],
                "seller_ids":  order_report["seller_ids"][:3],
                "payment_ids": [f"{order_id}:{p['payment_sequential']}"
                                for p in payments][:5],
            },
            "customer_context": {
                "customer_unique_id": customer_report["customer_unique_id"],
                "related_order_ids":  customer_report["related_order_ids"][:5],
            },
            "product_context": {
                "product_ids":    order_report["product_ids"][:5],
                "category_names": order_report["category_names"][:5],
            },
            "delivery_analysis": {
                "delivered_at":           logistics_report.get("delivered_at"),
                "estimated_delivery_at":  logistics_report.get("estimated_delivery_at"),
                "carrier_handoff_at":     logistics_report.get("carrier_handoff_at"),
                "delivery_variance_hours": logistics_report.get("delivery_variance_hours"),
                "seller_handoff_analysis": logistics_report.get("seller_handoff_analysis", []),
                "late_handoff_seller_ids": logistics_report.get("late_handoff_seller_ids", []),
            },
            "payment_reconciliation": {
                "currency":         "BRL",
                "item_total_brl":   billing_report.get("item_total_brl"),
                "freight_total_brl": billing_report.get("freight_total_brl"),
                "expected_total_brl": billing_report.get("expected_total_brl"),
                "payment_total_brl": billing_report.get("payment_total_brl"),
                "difference_brl":   billing_report.get("difference_brl"),
                "reconciled":       billing_report.get("reconciled"),
                "payment_types":    billing_report.get("payment_types", []),
            },
            "root_cause_analysis": {
                "ranked_causes": [
                    {"cause_code": policy_decision["root_cause_code"], "rank": 1}
                ],
                "responsible_parties": policy_decision["responsible_parties"],
            },
            "evidence_ids":   policy_decision["evidence_ids"],
            "financial_resolution": {
                "currency":               "BRL",
                "responsible_party":      policy_decision["responsible_party_id"],
                "recommended_refund_brl": policy_decision["refund_amount"],
            },
            "resolution_actions": policy_decision["actions"],
        }

        # ── 7. Verifier (Python QA) ────────────────────────────────────
        validated = self.verifier.validate(raw_output)
        return validated, trace

    # ------------------------------------------------------------------

    def _order_not_found(self, case_id: str, order_id: str) -> dict:
        return {
            "case_id": case_id,
            "case_assessment": {
                "primary_issue": "unsupported_late_claim",
                "secondary_issues": [],
                "case_status": "no_action",
                "confidence": 0.0,
            },
            "affected_entities": {"order_ids": [order_id], "item_ids": [],
                                   "seller_ids": [], "payment_ids": []},
            "customer_context": {"customer_unique_id": None, "related_order_ids": []},
            "product_context": {"product_ids": [], "category_names": []},
            "delivery_analysis": {
                "delivered_at": None, "estimated_delivery_at": None,
                "carrier_handoff_at": None, "delivery_variance_hours": None,
                "seller_handoff_analysis": [], "late_handoff_seller_ids": [],
            },
            "payment_reconciliation": {
                "currency": "BRL", "item_total_brl": None, "freight_total_brl": None,
                "expected_total_brl": None, "payment_total_brl": 0.0,
                "difference_brl": None, "reconciled": None, "payment_types": [],
            },
            "root_cause_analysis": {
                "ranked_causes": [{"cause_code": "DELIVERY_WITHIN_ESTIMATE", "rank": 1}],
                "responsible_parties": [],
            },
            "evidence_ids": [f"order:{order_id}", "policy:DELIVERY_WITHIN_ESTIMATE"],
            "financial_resolution": {
                "currency": "BRL", "responsible_party": None,
                "recommended_refund_brl": 0.0,
            },
            "resolution_actions": ["reject_late_refund"],
        }
