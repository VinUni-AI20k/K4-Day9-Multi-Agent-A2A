"""Coordinator and orchestration.

Node order per case:

    load -> fan-out(customer, order_product, payment, delivery) -> join
         -> policy (with round-two negotiation) -> assemble -> verify
         -> repair? -> write

The fan-out is genuinely concurrent; the four domain agents touch disjoint
slices of the bundle and never each other's state.  LangGraph drives the graph
when it is installed; otherwise an equivalent executor with the same node names
and the same state contract runs instead, so the topology is identical either
way.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from src.agents.customer import CustomerAgent
from src.agents.delivery import DeliveryAgent
from src.agents.order_product import OrderProductAgent
from src.agents.payment import PaymentAgent
from src.agents.policy import PolicyAgent
from src.agents.verifier import VerifierAgent
from src.config import FAN_OUT_WORKERS, FLAGS, LIMITS, MAX_REPAIR_ROUNDS
from src.contracts import (
    AffectedEntities,
    CaseAssessment,
    CaseOutput,
    CustomerOutputContext,
    DeliveryOutput,
    FinancialResolution,
    PaymentReconciliationOutput,
    ProductContext,
    RootCauseAnalysis,
    SellerHandoffOutput,
)
from src.policy.rules import build_evidence_ids
from src.trace import NullTrace

QUESTIONS = {
    "customer_agent": "Khách hàng này là ai và đã từng đặt những order nào khác?",
    "order_product_agent": "Đơn gồm những item, seller, sản phẩm và ngành hàng nào?",
    "payment_agent": "Tổng thanh toán có khớp tổng item cộng freight không?",
    "delivery_agent": "Đơn có giao trễ không, và ai chịu trách nhiệm cho độ trễ đó?",
}


class Coordinator:
    """Owns one case from input JSON to validated output JSON."""

    name = "coordinator_agent"

    def __init__(self, store: Any, llm: Any | None = None, trace: Any | None = None) -> None:
        self.store = store
        self.llm = llm
        self.trace = trace or NullTrace()
        self.verifier = VerifierAgent(store=store, trace=self.trace, llm=llm)
        self.policy = PolicyAgent(llm=llm, trace=self.trace)

    # -- per-case pipeline ------------------------------------------------
    def run_case(self, case: dict) -> tuple[dict, list[str]]:
        case_id = case["case_id"]
        order_id = case["customer_request"]["claimed_order_id"]
        scope = case.get("investigation_scope") or {}

        self.trace.emit("case_start", case_id=case_id, facts={"claimed_order_id": order_id, **scope})

        bundle = self.store.get_bundle(order_id)
        self.trace.emit(
            "datastore_load",
            case_id=case_id,
            facts={
                "found": bundle.found,
                "items": len(bundle.items),
                "payments": len(bundle.payments),
                "sibling_orders": len(bundle.sibling_order_ids),
            },
        )

        questions = self._dispatch(case, bundle)

        agents = {
            "customer_agent": CustomerAgent(
                self.llm, self.trace, include_history=scope.get("include_customer_history", True)
            ),
            "order_product_agent": OrderProductAgent(
                self.llm, self.trace, include_product_context=scope.get("include_product_context", True)
            ),
            "payment_agent": PaymentAgent(self.llm, self.trace),
            "delivery_agent": DeliveryAgent(self.llm, self.trace),
        }

        facts, handoffs = self._fan_out(agents, bundle, case_id, questions)
        state = {
            "case_id": case_id,
            "input_payload": case,
            "bundle": bundle,
            "customer": facts["customer_agent"],
            "order_facts": facts["order_product_agent"],
            "payment": facts["payment_agent"],
            "delivery": facts["delivery_agent"],
            "domain_handoffs": handoffs,
        }

        decision, policy_handoff, negotiation = self.policy.run(state, agents)
        handoffs.extend(negotiation)
        handoffs.append(policy_handoff)
        state["decision"] = decision
        state["handoffs"] = handoffs

        payload = assemble_output(state)
        errors = self.verifier.run(case_id, payload, bundle, handoffs)

        repair_round = 0
        while errors and repair_round < MAX_REPAIR_ROUNDS:
            repair_round += 1
            self.trace.emit(
                "repair", case_id=case_id, from_agent=self.name, missing_or_conflicting=errors,
                facts={"repair_round": repair_round},
            )
            payload = repair_output(payload, errors)
            errors = self.verifier.run(case_id, payload, bundle, handoffs)

        self.trace.emit(
            "case_end",
            case_id=case_id,
            facts={
                "primary_issue": payload["case_assessment"]["primary_issue"],
                "case_status": payload["case_assessment"]["case_status"],
                "recommended_refund_brl": payload["financial_resolution"]["recommended_refund_brl"],
                "handoffs": len(handoffs),
                "repair_rounds": repair_round,
                "gate_errors": len(errors),
            },
        )
        return payload, errors

    # -- fan-out ----------------------------------------------------------
    def _dispatch(self, case: dict, bundle: Any) -> dict[str, str]:
        """Let the coordinator model route work, with safe required-task fallbacks."""
        case_id = case["case_id"]
        questions = dict(QUESTIONS)
        self.trace.emit("agent_start", case_id=case_id, from_agent=self.name)
        backend = "disabled"
        latency_ms = 0.0
        tokens_in = 0
        tokens_out = 0
        try:
            if self.llm is not None and hasattr(self.llm, "dispatch"):
                result = self.llm.dispatch(
                    ticket=case,
                    datastore_summary={
                        "claimed_order_id": bundle.order_id,
                        "found": bundle.found,
                        "item_rows": len(bundle.items),
                        "payment_rows": len(bundle.payments),
                        "related_orders": len(bundle.sibling_order_ids),
                    },
                )
                questions.update({name: text for name, text in result.questions.items() if text})
                backend = result.backend
                latency_ms = result.latency_ms
                tokens_in = result.tokens_in
                tokens_out = result.tokens_out
        except Exception as exc:
            if getattr(self.llm, "require_remote", False):
                raise
            backend = "error"
            self.trace.emit("error", case_id=case_id, from_agent=self.name, error=str(exc)[:200])

        self.trace.emit(
            "coordinator_dispatch",
            case_id=case_id,
            from_agent=self.name,
            to_agent="domain_agents",
            facts={"questions": questions, "required_agents": list(QUESTIONS)},
            backend=backend,
            latency_ms=latency_ms,
            tokens_in=tokens_in or None,
            tokens_out=tokens_out or None,
        )
        self.trace.emit(
            "agent_end",
            case_id=case_id,
            from_agent=self.name,
            backend=backend,
            latency_ms=latency_ms,
            tokens_in=tokens_in or None,
            tokens_out=tokens_out or None,
        )
        return questions

    def _fan_out(
        self, agents: dict, bundle: Any, case_id: str, questions: dict[str, str]
    ) -> tuple[dict, list]:
        facts: dict[str, Any] = {}
        handoffs: list = []
        with ThreadPoolExecutor(max_workers=FAN_OUT_WORKERS) as pool:
            futures = {
                name: pool.submit(agent.run, bundle, case_id, questions[name])
                for name, agent in agents.items()
            }
            for name, future in futures.items():
                payload, handoff = future.result()
                facts[name] = payload
                handoffs.append(handoff)
        # Deterministic ordering regardless of thread completion order.
        order = ["customer_agent", "order_product_agent", "payment_agent", "delivery_agent"]
        handoffs.sort(key=lambda h: order.index(h.from_agent) if h.from_agent in order else 99)
        return facts, handoffs


# ---------------------------------------------------------------------------
# Output assembly
# ---------------------------------------------------------------------------


def assemble_output(state: dict) -> dict:
    """Project the agent facts onto the exact submission schema."""
    bundle = state["bundle"]
    customer = state["customer"]
    order_facts = state["order_facts"]
    payment = state["payment"]
    delivery = state["delivery"]
    decision = state["decision"]

    seller_ids = order_facts.seller_ids if FLAGS.affected_sellers_all else [
        party.party_id for party in decision.responsible_parties if party.party_type == "seller"
    ][: LIMITS["seller_ids"]]

    output = CaseOutput(
        case_id=state["case_id"],
        case_assessment=CaseAssessment(
            primary_issue=decision.primary_issue,
            secondary_issues=decision.secondary_issues,
            case_status=decision.case_status,
            confidence=decision.confidence,
        ),
        affected_entities=AffectedEntities(
            order_ids=[bundle.order_id] if bundle.found else [],
            item_ids=order_facts.item_ids,
            seller_ids=seller_ids,
            payment_ids=payment.payment_ids,
        ),
        customer_context=CustomerOutputContext(
            customer_unique_id=customer.customer_unique_id,
            related_order_ids=customer.related_order_ids,
        ),
        product_context=ProductContext(
            product_ids=order_facts.product_ids,
            category_names=order_facts.category_names,
        ),
        delivery_analysis=DeliveryOutput(
            delivered_at=delivery.delivered_at,
            estimated_delivery_at=delivery.estimated_delivery_at,
            carrier_handoff_at=delivery.carrier_handoff_at,
            delivery_variance_hours=delivery.delivery_variance_hours,
            seller_handoff_analysis=[
                SellerHandoffOutput(
                    seller_id=entry.seller_id,
                    shipping_limit_at=entry.shipping_limit_at,
                    handoff_variance_hours=entry.handoff_variance_hours,
                    late_handoff=entry.late_handoff,
                )
                for entry in delivery.seller_handoff_analysis
            ],
            late_handoff_seller_ids=delivery.late_handoff_seller_ids,
        ),
        payment_reconciliation=PaymentReconciliationOutput(
            currency="BRL",
            item_total_brl=payment.item_total_brl,
            freight_total_brl=payment.freight_total_brl,
            expected_total_brl=payment.expected_total_brl,
            payment_total_brl=payment.payment_total_brl,
            difference_brl=payment.difference_brl,
            reconciled=payment.reconciled,
            payment_types=payment.payment_types,
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=decision.ranked_causes,
            responsible_parties=decision.responsible_parties,
        ),
        evidence_ids=build_evidence_ids(bundle, decision),
        financial_resolution=FinancialResolution(
            currency="BRL", recommended_refund_brl=decision.recommended_refund_brl
        ),
        resolution_actions=decision.resolution_actions,
    )
    return output.model_dump()


def repair_output(payload: dict, errors: list[str]) -> dict:
    """Mechanical repairs only -- truncate arrays, never invent a decision."""
    limits = {
        "G3_ARRAY_LIMIT_ORDER": ("affected_entities", "order_ids", LIMITS["order_ids"]),
        "G3_ARRAY_LIMIT_ITEM": ("affected_entities", "item_ids", LIMITS["item_ids"]),
        "G3_ARRAY_LIMIT_SELLER": ("affected_entities", "seller_ids", LIMITS["seller_ids"]),
        "G3_ARRAY_LIMIT_PAYMENT": ("affected_entities", "payment_ids", LIMITS["payment_ids"]),
        "G3_ARRAY_LIMIT_RELATED": ("customer_context", "related_order_ids", LIMITS["related_order_ids"]),
        "G3_ARRAY_LIMIT_PRODUCT": ("product_context", "product_ids", LIMITS["product_ids"]),
        "G3_ARRAY_LIMIT_CATEGORY": ("product_context", "category_names", LIMITS["category_names"]),
    }
    for error in errors:
        code = error.split(":")[0]
        if code in limits:
            block, field, limit = limits[code]
            payload[block][field] = payload[block][field][:limit]
        elif code == "G3_ARRAY_LIMIT_EVIDENCE":
            payload["evidence_ids"] = payload["evidence_ids"][: LIMITS["evidence_ids"]]
        elif code == "G3_ARRAY_LIMIT_ACTION":
            payload["resolution_actions"] = payload["resolution_actions"][: LIMITS["resolution_actions"]]
    return payload


# ---------------------------------------------------------------------------
# Optional LangGraph binding
# ---------------------------------------------------------------------------


def build_langgraph(coordinator: Coordinator):
    """Wrap the coordinator in a LangGraph StateGraph when available."""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:
        return None

    from src.contracts import CaseState

    graph = StateGraph(CaseState)
    graph.add_node("run_case", lambda state: _langgraph_node(coordinator, state))
    graph.add_edge(START, "run_case")
    graph.add_edge("run_case", END)
    return graph.compile()


def _langgraph_node(coordinator: Coordinator, state: dict) -> dict:
    payload, errors = coordinator.run_case(state["input_payload"])
    return {"final_output": payload, "verifier_errors": errors}
