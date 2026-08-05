"""
Coordinator Agent — orchestrates the entire investigation pipeline.
Receives a case, dispatches work to domain agents in sequence with explicit
handoffs, collects their results, and assembles the final output JSON.
"""

from agents.base_agent import BaseAgent
from agents.customer_agent import CustomerAgent
from agents.order_product_agent import OrderProductAgent
from agents.payment_agent import PaymentAgent
from agents.delivery_agent import DeliveryAgent
from agents.policy_agent import PolicyAgent
from agents.verifier_agent import VerifierAgent


class CoordinatorAgent(BaseAgent):
    """Top-level orchestrator that coordinates all domain agents."""

    def __init__(self, data_loader):
        super().__init__("coordinator", data_loader)
        # Create domain agents
        self.customer_agent = CustomerAgent(data_loader)
        self.order_product_agent = OrderProductAgent(data_loader)
        self.payment_agent = PaymentAgent(data_loader)
        self.delivery_agent = DeliveryAgent(data_loader)
        self.policy_agent = PolicyAgent(data_loader)
        self.verifier_agent = VerifierAgent(data_loader)

    def process(self, context: dict) -> dict:
        case_id = context.get("case_id", "")
        order_id = context.get("claimed_order_id", "")

        self.log_action(case_id, "start_case", {
            "case_id": case_id,
            "order_id": order_id
        })

        # ---- Phase 1: Customer Agent ----
        self.handoff(case_id, "customer_agent", {"order_id": order_id})
        customer_result = self.customer_agent.process({
            "case_id": case_id,
            "order_id": order_id
        })
        self.log_action(case_id, "received_from_customer_agent", {
            "customer_unique_id": customer_result.get("customer_unique_id"),
            "related_orders": len(customer_result.get("related_order_ids", []))
        })

        # ---- Phase 2: Order & Product Agent ----
        self.handoff(case_id, "order_product_agent", {"order_id": order_id})
        order_product_result = self.order_product_agent.process({
            "case_id": case_id,
            "order_id": order_id
        })
        self.log_action(case_id, "received_from_order_product_agent", {
            "items": len(order_product_result.get("items", [])),
            "sellers": len(order_product_result.get("seller_ids", []))
        })

        # ---- Phase 3: Payment Agent ----
        self.handoff(case_id, "payment_agent", {
            "order_id": order_id,
            "items": order_product_result.get("items", [])
        })
        payment_result = self.payment_agent.process({
            "case_id": case_id,
            "order_id": order_id,
            "items": order_product_result.get("items", [])
        })
        self.log_action(case_id, "received_from_payment_agent", {
            "payment_total": payment_result.get("payment_total_brl"),
            "reconciled": payment_result.get("reconciled")
        })

        # ---- Phase 4: Delivery Agent ----
        self.handoff(case_id, "delivery_agent", {
            "order_id": order_id,
            "order_data": "order_data",
            "seller_shipping_limits": "limits"
        })
        delivery_result = self.delivery_agent.process({
            "case_id": case_id,
            "order_id": order_id,
            "order_data": order_product_result.get("order_data", {}),
            "seller_shipping_limits": order_product_result.get("seller_shipping_limits", {})
        })
        self.log_action(case_id, "received_from_delivery_agent", {
            "delivery_variance_hours": delivery_result.get("delivery_variance_hours"),
            "late_handoff_sellers": delivery_result.get("late_handoff_seller_ids", [])
        })

        # ---- Phase 5: Policy Agent ----
        self.handoff(case_id, "policy_agent", {
            "order_status": order_product_result.get("order_status"),
            "payment_result": "payment_data",
            "delivery_result": "delivery_data"
        })
        policy_result = self.policy_agent.process({
            "case_id": case_id,
            "order_status": order_product_result.get("order_status", ""),
            "payment_result": payment_result,
            "delivery_result": delivery_result,
            "order_product_result": order_product_result,
            "customer_result": customer_result,
        })
        self.log_action(case_id, "received_from_policy_agent", {
            "primary_issue": policy_result.get("primary_issue"),
            "case_status": policy_result.get("case_status"),
            "refund": policy_result.get("recommended_refund_brl")
        })

        # ---- Phase 6: Assemble output ----
        output = self._assemble_output(
            case_id, order_id,
            customer_result, order_product_result,
            payment_result, delivery_result, policy_result
        )

        # ---- Phase 7: Verifier Agent ----
        self.handoff(case_id, "verifier_agent", {"output": "assembled_output"})
        verified_output = self.verifier_agent.process({
            "case_id": case_id,
            "output": output
        })

        # Remove internal verification field
        verified_output.pop("_verification_errors", None)

        self.log_action(case_id, "case_complete", {
            "case_id": case_id,
            "primary_issue": policy_result.get("primary_issue")
        })

        return verified_output

    def _assemble_output(self, case_id, order_id,
                          customer_result, order_product_result,
                          payment_result, delivery_result, policy_result):
        """Assemble the final output JSON structure."""

        # Build evidence IDs
        evidence_ids = self._build_evidence_ids(
            order_id, order_product_result, payment_result,
            policy_result
        )

        output = {
            "case_id": case_id,
            "case_assessment": {
                "primary_issue": policy_result["primary_issue"],
                "secondary_issues": policy_result["secondary_issues"],
                "case_status": policy_result["case_status"],
                "confidence": policy_result["confidence"],
            },
            "affected_entities": {
                "order_ids": [order_id],
                "item_ids": order_product_result.get("item_ids", []),
                "seller_ids": order_product_result.get("seller_ids", []),
                "payment_ids": payment_result.get("payment_ids", []),
            },
            "customer_context": {
                "customer_unique_id": customer_result.get("customer_unique_id"),
                "related_order_ids": customer_result.get("related_order_ids", []),
            },
            "product_context": {
                "product_ids": order_product_result.get("product_ids", []),
                "category_names": order_product_result.get("category_names", []),
            },
            "delivery_analysis": {
                "delivered_at": delivery_result.get("delivered_at"),
                "estimated_delivery_at": delivery_result.get("estimated_delivery_at"),
                "carrier_handoff_at": delivery_result.get("carrier_handoff_at"),
                "delivery_variance_hours": delivery_result.get("delivery_variance_hours"),
                "seller_handoff_analysis": delivery_result.get("seller_handoff_analysis", []),
                "late_handoff_seller_ids": delivery_result.get("late_handoff_seller_ids", []),
            },
            "payment_reconciliation": {
                "currency": "BRL",
                "item_total_brl": payment_result.get("item_total_brl"),
                "freight_total_brl": payment_result.get("freight_total_brl"),
                "expected_total_brl": payment_result.get("expected_total_brl"),
                "payment_total_brl": payment_result.get("payment_total_brl"),
                "difference_brl": payment_result.get("difference_brl"),
                "reconciled": payment_result.get("reconciled"),
                "payment_types": payment_result.get("payment_types", []),
            },
            "root_cause_analysis": {
                "ranked_causes": policy_result.get("ranked_causes", []),
                "responsible_parties": policy_result.get("responsible_parties", []),
            },
            "evidence_ids": evidence_ids,
            "financial_resolution": {
                "currency": "BRL",
                "recommended_refund_brl": policy_result.get("recommended_refund_brl", 0),
            },
            "resolution_actions": policy_result.get("resolution_actions", []),
        }

        return output

    def _build_evidence_ids(self, order_id, order_product_result,
                            payment_result, policy_result):
        """Build evidence IDs from data that exists in CSV."""
        evidence = []

        # order evidence
        evidence.append(f"order:{order_id}")

        # item evidence
        for item_id in order_product_result.get("item_ids", []):
            evidence.append(f"item:{item_id}")

        # payment evidence
        for pay_id in payment_result.get("payment_ids", []):
            evidence.append(f"payment:{pay_id}")

        # seller evidence (responsible sellers)
        responsible = policy_result.get("responsible_parties", [])
        for rp in responsible:
            if rp["party_type"] == "seller":
                evidence.append(f"seller:{rp['party_id']}")

        # policy evidence
        for rc in policy_result.get("ranked_causes", []):
            evidence.append(f"policy:{rc['cause_code']}")

        # Limit to 20
        return evidence[:20]

    def collect_all_traces(self):
        """Gather trace entries from all sub-agents."""
        traces = []
        traces.extend(self.get_trace())
        traces.extend(self.customer_agent.get_trace())
        traces.extend(self.order_product_agent.get_trace())
        traces.extend(self.payment_agent.get_trace())
        traces.extend(self.delivery_agent.get_trace())
        traces.extend(self.policy_agent.get_trace())
        traces.extend(self.verifier_agent.get_trace())
        # Sequence is emitted by a process-wide counter in BaseAgent, so it
        # remains reliable even when the OS clock has coarse resolution.
        traces.sort(key=lambda x: x.get("sequence", 0))
        return traces

    def clear_all_traces(self):
        """Clear trace entries from all agents."""
        self.clear_trace()
        self.customer_agent.clear_trace()
        self.order_product_agent.clear_trace()
        self.payment_agent.clear_trace()
        self.delivery_agent.clear_trace()
        self.policy_agent.clear_trace()
        self.verifier_agent.clear_trace()
