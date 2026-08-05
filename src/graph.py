import json
from typing import Dict, Any, List
from langgraph.graph import StateGraph, END
from src.contracts import (
    CaseState, OrderBundle, CustomerContext, OrderFacts,
    DeliveryAnalysis, PaymentReconciliation, PolicyDecision,
    RankedCause, ResponsibleParty, Handoff, CaseOutput,
    CaseAssessment, AffectedEntities, CustomerOutputContext,
    ProductContext, DeliveryOutput, PaymentReconciliationOutput,
    RootCauseAnalysis, FinancialResolution, SellerHandoffOutput
)
from src.datastore import datastore
from src.agents.base import BaseAgent
from src.trace import tracer
from src.llm import llm_client
from src.config import MAX_REPAIR_ROUNDS, OUTPUT_DIR, PROMPTS_DIR

# =====================================================================
# Stub Domain Agents (A10: allow e2e execution from day 1)
# =====================================================================

class CustomerStubAgent(BaseAgent):
    def __init__(self):
        super().__init__("customer_agent")

    def process(self, state: CaseState) -> tuple[dict, list[str], list[str], str]:
        bundle: OrderBundle = state.get("bundle")
        if not bundle or not bundle.found:
            context = CustomerContext(customer_unique_id=None, related_order_ids=[], is_repeat_customer=False)
            return context.model_dump(), [], [], "No customer data found"

        scope = state.get("input_payload", {}).get("investigation_scope", {})
        include_history = scope.get("include_customer_history", True)
        
        related_ids = bundle.sibling_order_ids[:5] if include_history else []
        is_repeat = len(bundle.sibling_order_ids) >= 1

        context = CustomerContext(
            customer_unique_id=bundle.customer_unique_id,
            related_order_ids=related_ids,
            is_repeat_customer=is_repeat
        )
        return context.model_dump(), [], [], "Customer history analyzed"

class OrderProductStubAgent(BaseAgent):
    def __init__(self):
        super().__init__("order_product_agent")

    def process(self, state: CaseState) -> tuple[dict, list[str], list[str], str]:
        bundle: OrderBundle = state.get("bundle")
        if not bundle or not bundle.found or not bundle.order:
            facts = OrderFacts(
                order_status=None, item_ids=[], seller_ids=[], product_ids=[],
                category_names=[], item_count=0, seller_count=0, category_count=0,
                item_total_brl=None, freight_total_brl=None
            )
            return facts.model_dump(), [], [], "No order data found"

        order_id = bundle.order_id
        items = bundle.items

        item_ids = [f"{item.order_id}:{item.order_item_id}" for item in items[:5]]
        
        # Unique preserving order
        seller_ids = list(dict.fromkeys(item.seller_id for item in items))[:3]
        product_ids = list(dict.fromkeys(item.product_id for item in items))[:5]
        
        cats = [bundle.product_categories.get(p) for p in product_ids if bundle.product_categories.get(p)]
        category_names = list(dict.fromkeys(cats))[:5]

        item_count = len(items)
        seller_count = len(dict.fromkeys(item.seller_id for item in items))
        category_count = len(dict.fromkeys(bundle.product_categories.get(item.product_id) for item in items if bundle.product_categories.get(item.product_id)))

        item_total = sum(item.price for item in items) if items else None
        freight_total = sum(item.freight_value for item in items) if items else None

        facts = OrderFacts(
            order_status=bundle.order.order_status,
            item_ids=item_ids,
            seller_ids=seller_ids,
            product_ids=product_ids,
            category_names=category_names,
            item_count=item_count,
            seller_count=seller_count,
            category_count=category_count,
            item_total_brl=item_total,
            freight_total_brl=freight_total
        )
        ev_ids = [f"order:{order_id}"] + [f"item:{iid}" for iid in item_ids]
        return facts.model_dump(), ev_ids, [], "Order & product facts extracted"

class PaymentStubAgent(BaseAgent):
    def __init__(self):
        super().__init__("payment_agent")

    def process(self, state: CaseState) -> tuple[dict, list[str], list[str], str]:
        bundle: OrderBundle = state.get("bundle")
        if not bundle or not bundle.found:
            recon = PaymentReconciliation(
                currency="BRL", item_total_brl=None, freight_total_brl=None,
                expected_total_brl=None, payment_total_brl=0.0, difference_brl=None,
                reconciled=None, payment_types=[], payment_ids=[], payment_row_count=0
            )
            return recon.model_dump(), [], [], "No payment data found"

        items = bundle.items
        payments = bundle.payments

        item_total = round(sum(i.price for i in items), 2) if items else None
        freight_total = round(sum(i.freight_value for i in items), 2) if items else None
        expected_total = round(item_total + freight_total, 2) if (item_total is not None and freight_total is not None) else None

        payment_total = round(sum(p.payment_value for p in payments), 2)
        diff = round(payment_total - expected_total, 2) if expected_total is not None else None
        reconciled = (abs(diff) < 0.01) if diff is not None else None

        pay_types = list(dict.fromkeys(p.payment_type for p in payments))
        pay_ids = [f"{p.order_id}:{p.payment_sequential}" for p in payments[:5]]

        recon = PaymentReconciliation(
            currency="BRL",
            item_total_brl=item_total,
            freight_total_brl=freight_total,
            expected_total_brl=expected_total,
            payment_total_brl=payment_total,
            difference_brl=diff,
            reconciled=reconciled,
            payment_types=pay_types,
            payment_ids=pay_ids,
            payment_row_count=len(payments)
        )
        ev_ids = [f"payment:{pid}" for pid in pay_ids]
        return recon.model_dump(), ev_ids, [], "Payment reconciliation complete"

class DeliveryStubAgent(BaseAgent):
    def __init__(self):
        super().__init__("delivery_agent")

    def process(self, state: CaseState) -> tuple[dict, list[str], list[str], str]:
        bundle: OrderBundle = state.get("bundle")
        if not bundle or not bundle.found or not bundle.order:
            delivery = DeliveryAnalysis(
                delivered_at=None, estimated_delivery_at=None, carrier_handoff_at=None,
                delivery_variance_hours=None, seller_handoff_analysis=[],
                late_handoff_seller_ids=[], is_late_delivery=False
            )
            return delivery.model_dump(), [], [], "No delivery data found"

        order = bundle.order
        delivery = DeliveryAnalysis(
            delivered_at=order.order_delivered_customer_date,
            estimated_delivery_at=order.order_estimated_delivery_date,
            carrier_handoff_at=order.order_delivered_carrier_date,
            delivery_variance_hours=0.0,
            seller_handoff_analysis=[],
            late_handoff_seller_ids=[],
            is_late_delivery=False
        )
        return delivery.model_dump(), [f"order:{order.order_id}"], [], "Delivery analysis complete"

class PolicyStubAgent(BaseAgent):
    def __init__(self):
        super().__init__("policy_agent")

    def process(self, state: CaseState) -> tuple[dict, list[str], list[str], str]:
        bundle: OrderBundle = state.get("bundle")
        if not bundle or not bundle.found:
            decision = PolicyDecision(
                primary_issue="unsupported_late_claim",
                secondary_issues=[],
                case_status="no_action",
                confidence=1.0,
                ranked_causes=[RankedCause(cause_code="DELIVERY_WITHIN_ESTIMATE", rank=1)],
                responsible_parties=[ResponsibleParty(party_type="platform", party_id="platform")],
                recommended_refund_brl=0.0,
                resolution_actions=[],
                rationale="Order ID not found in dataset"
            )
            return decision.model_dump(), [], [], "Policy decision generated"

        decision = PolicyDecision(
            primary_issue="unsupported_late_claim",
            secondary_issues=[],
            case_status="no_action",
            confidence=0.95,
            ranked_causes=[RankedCause(cause_code="DELIVERY_WITHIN_ESTIMATE", rank=1)],
            responsible_parties=[ResponsibleParty(party_type="platform", party_id="platform")],
            recommended_refund_brl=0.0,
            resolution_actions=[],
            rationale="Delivery was within estimate"
        )
        return decision.model_dump(), [], [], "Policy decision generated"

class VerifierStubAgent(BaseAgent):
    def __init__(self):
        super().__init__("verifier_agent")

    def process(self, state: CaseState) -> tuple[dict, list[str], list[str], str]:
        # Trả về danh sách lỗi (rỗng nếu PASS)
        return {"errors": []}, [], [], "Verification passed"

# =====================================================================
# Node Functions for LangGraph
# =====================================================================

def node_load(state: CaseState) -> Dict[str, Any]:
    payload = state.get("input_payload", {})
    claimed_order_id = payload.get("customer_request", {}).get("claimed_order_id", "")
    bundle = datastore.get_bundle(claimed_order_id)
    tracer.emit(
        "datastore_load",
        case_id=state.get("case_id", "EC_000"),
        order_id=claimed_order_id,
        found=bundle.found,
    )
    return {"bundle": bundle}

def node_coordinator(state: CaseState) -> Dict[str, Any]:
    payload = dict(state.get("input_payload", {}))
    customer_msg = payload.get("customer_request", {}).get("message", "")
    scope = payload.get("investigation_scope", {})
    
    prompt_template = (PROMPTS_DIR / "coordinator.md").read_text(encoding="utf-8")
    system_prompt = prompt_template.format(
        customer_message=customer_msg,
        investigation_scope=json.dumps(scope, ensure_ascii=False),
    )
    user_prompt = "Generate the four domain questions as one JSON object."
    verifier_errors = payload.get("_verifier_errors", [])
    if verifier_errors:
        user_prompt += f" Address these verifier errors: {verifier_errors}."
    
    fallback = {
        "customer_question": "Check customer history",
        "order_product_question": "Check order items and products",
        "payment_question": "Reconcile payments",
        "delivery_question": "Check delivery dates"
    }
    questions, _, _, _ = llm_client.generate_json(system_prompt, user_prompt, fallback_response=fallback)
    payload["_coordinator_questions"] = questions
    return {"input_payload": payload}

def node_customer(state: CaseState) -> Dict[str, Any]:
    agent = CustomerStubAgent()
    questions = state.get("input_payload", {}).get("_coordinator_questions", {})
    q = questions.get("customer_question", "") or "Analyze customer history"
    facts, handoff = agent.run(state, question=q)
    return {"customer": CustomerContext(**facts), "handoffs": [handoff]}

def node_order_product(state: CaseState) -> Dict[str, Any]:
    agent = OrderProductStubAgent()
    questions = state.get("input_payload", {}).get("_coordinator_questions", {})
    q = questions.get("order_product_question", "") or "Analyze order items"
    facts, handoff = agent.run(state, question=q)
    return {"order_facts": OrderFacts(**facts), "handoffs": [handoff]}

def node_payment(state: CaseState) -> Dict[str, Any]:
    agent = PaymentStubAgent()
    questions = state.get("input_payload", {}).get("_coordinator_questions", {})
    q = questions.get("payment_question", "") or "Reconcile payments"
    facts, handoff = agent.run(state, question=q)
    return {"payment": PaymentReconciliation(**facts), "handoffs": [handoff]}

def node_delivery(state: CaseState) -> Dict[str, Any]:
    agent = DeliveryStubAgent()
    questions = state.get("input_payload", {}).get("_coordinator_questions", {})
    q = questions.get("delivery_question", "") or "Check delivery variance"
    facts, handoff = agent.run(state, question=q)
    return {"delivery": DeliveryAnalysis(**facts), "handoffs": [handoff]}

def node_policy(state: CaseState) -> Dict[str, Any]:
    agent = PolicyStubAgent()
    facts, _, _, _ = agent.process(state)
    decision = PolicyDecision(**facts)
    tracer.emit("policy_decision", case_id=state.get("case_id"), decision=decision.model_dump())
    return {"decision": decision}

def node_verifier(state: CaseState) -> Dict[str, Any]:
    bundle = state.get("bundle")
    case_id = state.get("case_id", "EC_001")

    if not bundle or not bundle.found:
        case_out = build_empty_case_output(case_id)
        tracer.emit("verify_pass", case_id=case_id)
        return {"verifier_errors": [], "final_output": case_out.model_dump()}

    agent = VerifierStubAgent()
    res, _, _, _ = agent.process(state)
    errors = res.get("errors", [])

    cust = state.get("customer", CustomerContext(
        customer_unique_id=None,
        related_order_ids=[],
        is_repeat_customer=False
    ))
    of = state.get("order_facts", OrderFacts(
        order_status=None,
        item_ids=[],
        seller_ids=[],
        product_ids=[],
        category_names=[],
        item_count=0,
        seller_count=0,
        category_count=0,
        item_total_brl=None,
        freight_total_brl=None
    ))
    deliv = state.get("delivery", DeliveryAnalysis(
        delivered_at=None,
        estimated_delivery_at=None,
        carrier_handoff_at=None,
        delivery_variance_hours=None,
        seller_handoff_analysis=[],
        late_handoff_seller_ids=[],
        is_late_delivery=False
    ))
    pay = state.get("payment", PaymentReconciliation(
        currency="BRL",
        item_total_brl=None,
        freight_total_brl=None,
        expected_total_brl=None,
        payment_total_brl=0.0,
        difference_brl=None,
        reconciled=None,
        payment_types=[],
        payment_ids=[],
        payment_row_count=0
    ))
    dec = state.get("decision", PolicyDecision(
        primary_issue="unsupported_late_claim",
        secondary_issues=[],
        case_status="no_action",
        confidence=0.95,
        ranked_causes=[RankedCause(cause_code="DELIVERY_WITHIN_ESTIMATE", rank=1)],
        responsible_parties=[ResponsibleParty(party_type="platform", party_id="platform")],
        recommended_refund_brl=0.0,
        resolution_actions=[],
        rationale=""
    ))

    # Combine evidence IDs from handoffs
    evidence_ids = []
    for h in state.get("handoffs", []):
        evidence_ids.extend(h.evidence_ids)
    evidence_ids = list(dict.fromkeys(evidence_ids))[:20]

    seller_handoffs = [
        SellerHandoffOutput(
            seller_id=s.seller_id,
            shipping_limit_at=s.shipping_limit_at,
            handoff_variance_hours=s.handoff_variance_hours,
            late_handoff=s.late_handoff
        ) for s in deliv.seller_handoff_analysis
    ]

    case_out = CaseOutput(
        case_id=case_id,
        case_assessment=CaseAssessment(
            primary_issue=dec.primary_issue,
            secondary_issues=dec.secondary_issues,
            case_status=dec.case_status,
            confidence=dec.confidence
        ),
        affected_entities=AffectedEntities(
            order_ids=[bundle.order_id] if bundle and bundle.found else [],
            item_ids=of.item_ids,
            seller_ids=of.seller_ids,
            payment_ids=pay.payment_ids
        ),
        customer_context=CustomerOutputContext(
            customer_unique_id=cust.customer_unique_id,
            related_order_ids=cust.related_order_ids
        ),
        product_context=ProductContext(
            product_ids=of.product_ids,
            category_names=of.category_names
        ),
        delivery_analysis=DeliveryOutput(
            delivered_at=deliv.delivered_at,
            estimated_delivery_at=deliv.estimated_delivery_at,
            carrier_handoff_at=deliv.carrier_handoff_at,
            delivery_variance_hours=deliv.delivery_variance_hours,
            seller_handoff_analysis=seller_handoffs,
            late_handoff_seller_ids=deliv.late_handoff_seller_ids
        ),
        payment_reconciliation=PaymentReconciliationOutput(
            currency="BRL",
            item_total_brl=pay.item_total_brl,
            freight_total_brl=pay.freight_total_brl,
            expected_total_brl=pay.expected_total_brl,
            payment_total_brl=pay.payment_total_brl,
            difference_brl=pay.difference_brl,
            reconciled=pay.reconciled,
            payment_types=pay.payment_types
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=dec.ranked_causes,
            responsible_parties=dec.responsible_parties
        ),
        evidence_ids=evidence_ids,
        financial_resolution=FinancialResolution(
            currency="BRL",
            recommended_refund_brl=dec.recommended_refund_brl
        ),
        resolution_actions=dec.resolution_actions
    )

    tracer.emit(
        "verify_fail" if errors else "verify_pass",
        case_id=case_id,
        missing_or_conflicting=errors,
    )
    return {"verifier_errors": errors, "final_output": case_out.model_dump()}


def build_empty_case_output(case_id: str) -> CaseOutput:
    """Contracted no-evidence output for missing orders or exhausted repairs."""
    return CaseOutput(
        case_id=case_id,
        case_assessment=CaseAssessment(
            primary_issue="unsupported_late_claim",
            secondary_issues=[],
            case_status="no_action",
            confidence=0.1,
        ),
        affected_entities=AffectedEntities(
            order_ids=[], item_ids=[], seller_ids=[], payment_ids=[]
        ),
        customer_context=CustomerOutputContext(
            customer_unique_id=None, related_order_ids=[]
        ),
        product_context=ProductContext(product_ids=[], category_names=[]),
        delivery_analysis=DeliveryOutput(
            delivered_at=None,
            estimated_delivery_at=None,
            carrier_handoff_at=None,
            delivery_variance_hours=None,
            seller_handoff_analysis=[],
            late_handoff_seller_ids=[],
        ),
        payment_reconciliation=PaymentReconciliationOutput(
            currency="BRL",
            item_total_brl=None,
            freight_total_brl=None,
            expected_total_brl=None,
            payment_total_brl=0.0,
            difference_brl=None,
            reconciled=None,
            payment_types=[],
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=[], responsible_parties=[]
        ),
        evidence_ids=[],
        financial_resolution=FinancialResolution(
            currency="BRL", recommended_refund_brl=0.0
        ),
        resolution_actions=[],
    )


def node_repair(state: CaseState) -> Dict[str, Any]:
    repair_round = state.get("repair_round", 0) + 1
    payload = dict(state.get("input_payload", {}))
    payload["_verifier_errors"] = list(state.get("verifier_errors", []))
    tracer.emit(
        "repair",
        case_id=state.get("case_id", "EC_000"),
        repair_round=repair_round,
        missing_or_conflicting=state.get("verifier_errors", []),
    )
    return {"repair_round": repair_round, "input_payload": payload}


def node_safe_failure(state: CaseState) -> Dict[str, Any]:
    case_id = state.get("case_id", "EC_000")
    errors = state.get("verifier_errors", [])
    tracer.emit(
        "error",
        case_id=case_id,
        error=f"Verification failed after {MAX_REPAIR_ROUNDS} repairs: {errors}",
    )
    return {"final_output": build_empty_case_output(case_id).model_dump()}


def node_write(state: CaseState) -> Dict[str, Any]:
    case_id = state.get("case_id", "EC_000")
    output = CaseOutput.model_validate(state.get("final_output", {}))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_file = OUTPUT_DIR / f"{case_id}.json"
    temporary_file = output_file.with_suffix(".json.tmp")
    temporary_file.write_text(
        json.dumps(output.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary_file.replace(output_file)
    return {"final_output": output.model_dump()}

def route_after_load(state: CaseState) -> str:
    bundle = state.get("bundle")
    if bundle and not bundle.found:
        return "verifier"
    return "coordinator"

def route_after_verifier(state: CaseState) -> str:
    errors = state.get("verifier_errors", [])
    repair_round = state.get("repair_round", 0)
    if not errors:
        return "write"
    if repair_round < MAX_REPAIR_ROUNDS:
        return "repair"
    return "safe_failure"

# =====================================================================
# LangGraph Workflow Construction
# =====================================================================

def build_graph():
    workflow = StateGraph(CaseState)

    workflow.add_node("load", node_load)
    workflow.add_node("coordinator", node_coordinator)
    workflow.add_node("customer", node_customer)
    workflow.add_node("order_product", node_order_product)
    workflow.add_node("payment", node_payment)
    workflow.add_node("delivery", node_delivery)
    workflow.add_node("policy", node_policy)
    workflow.add_node("verifier", node_verifier)
    workflow.add_node("repair", node_repair)
    workflow.add_node("safe_failure", node_safe_failure)
    workflow.add_node("write", node_write)

    workflow.set_entry_point("load")
    workflow.add_conditional_edges("load", route_after_load)

    # Fan-out to 4 parallel agents
    workflow.add_edge("coordinator", "customer")
    workflow.add_edge("coordinator", "order_product")
    workflow.add_edge("coordinator", "payment")
    workflow.add_edge("coordinator", "delivery")

    # Fan-in / Join into policy
    workflow.add_edge("customer", "policy")
    workflow.add_edge("order_product", "policy")
    workflow.add_edge("payment", "policy")
    workflow.add_edge("delivery", "policy")

    workflow.add_edge("policy", "verifier")

    workflow.add_conditional_edges("verifier", route_after_verifier)
    workflow.add_edge("repair", "coordinator")
    workflow.add_edge("safe_failure", "write")
    workflow.add_edge("write", END)

    return workflow.compile()

app_graph = build_graph()
