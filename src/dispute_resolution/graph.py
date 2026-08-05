"""Agent-routed LangGraph topology owned by the Coordinator."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypeVar

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from dispute_resolution.agents.protocols import PolicyInputs
from dispute_resolution.config import MODEL_NAME
from dispute_resolution.errors import HandoffContractError, VerificationError
from dispute_resolution.runtime import RuntimeServices
from dispute_resolution.schemas.case import (
    AffectedEntities,
    CaseOutput,
    CustomerContext,
    ProductContext,
)
from dispute_resolution.schemas.handoffs import (
    CustomerHandoff,
    DeliveryHandoff,
    HandoffBase,
    OrderHandoff,
    PaymentHandoff,
    PolicyHandoff,
    RouteTarget,
    RouterHandoff,
    RouterSnapshot,
    VerificationHandoff,
)
from dispute_resolution.state import InvestigationState

HandoffT = TypeVar("HandoffT", bound=HandoffBase)


def _stable_unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _check_handoff(
    handoff: HandoffBase,
    *,
    case_id: str,
    run_id: str,
    expected_agent: str,
) -> None:
    mismatches: list[str] = []
    if handoff.case_id != case_id:
        mismatches.append(f"case_id={handoff.case_id!r}")
    if handoff.run_id != run_id:
        mismatches.append(f"run_id={handoff.run_id!r}")
    if handoff.from_agent != expected_agent:
        mismatches.append(f"from_agent={handoff.from_agent!r}")
    if mismatches:
        raise HandoffContractError(
            f"Invalid {expected_agent} handoff: " + ", ".join(mismatches)
        )


async def _execute_agent(
    *,
    services: RuntimeServices,
    case_id: str,
    agent_name: str,
    operation: Callable[[], Awaitable[HandoffT]],
) -> HandoffT:
    services.trace.emit(
        "agent_started",
        case_id=case_id,
        producer=agent_name,
        payload={"model": MODEL_NAME},
    )
    try:
        handoff = await operation()
        _check_handoff(
            handoff,
            case_id=case_id,
            run_id=services.run_id,
            expected_agent=agent_name,
        )
        services.trace.emit(
            "agent_response",
            case_id=case_id,
            producer=agent_name,
            payload={
                "status": "success",
                "rationale_summary": handoff.rationale_summary,
                "usage": handoff.usage,
            },
        )
        services.trace.emit(
            "handoff",
            case_id=case_id,
            producer=agent_name,
            consumer=handoff.to_agent,
            payload=handoff.model_dump(mode="json"),
        )
        return handoff
    except Exception as exc:
        services.trace.emit(
            "agent_response",
            case_id=case_id,
            producer=agent_name,
            payload={
                "status": "error",
                "error_type": type(exc).__name__,
                "message": str(exc),
            },
        )
        raise


def _router_snapshot(state: InvestigationState) -> RouterSnapshot:
    verification = state.get("verification_handoff")
    verification_facts = getattr(verification, "facts", None)
    return RouterSnapshot(
        available_state_keys=sorted(
            key
            for key in state
            if key.endswith("_handoff") or key == "draft_output"
        ),
        route_history=state.get("route_history", []),
        verification_valid=getattr(verification_facts, "valid", None),
        verification_errors=getattr(verification_facts, "errors", []),
    )


def build_graph(services: RuntimeServices) -> CompiledStateGraph:
    if services.trace.active_run_id != services.run_id:
        raise RuntimeError(
            "Trace run is not active; call trace.start_run(services.run_id) first"
        )

    context = services.context()

    async def intake_node(state: InvestigationState) -> dict[str, Any]:
        case = state["case"]
        order_id = case.customer_request.claimed_order_id
        services.trace.emit(
            "case_started",
            case_id=case.case_id,
            producer="coordinator",
            payload={"claimed_order_id": order_id, "policy_version": case.policy_version},
        )
        services.repository.assert_order_exists(order_id)
        services.trace.emit(
            "tool_result",
            case_id=case.case_id,
            producer="coordinator",
            consumer="coordinator_router",
            payload={"tool": "assert_order_exists", "order_id": order_id, "exists": True},
        )
        return {}

    async def router_node(state: InvestigationState) -> Command[RouteTarget]:
        case = state["case"]
        handoff: RouterHandoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="coordinator_router",
            operation=lambda: services.router_agent.run(
                case, _router_snapshot(state), context
            ),
        )
        return Command(
            goto=handoff.facts.next_node,
            update={
                "routing_handoff": handoff,
                "route_history": [handoff.facts.next_node],
            },
        )

    async def customer_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        handoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="customer_agent",
            operation=lambda: services.customer_agent.run(case, context),
        )
        return Command(goto="coordinator_router", update={"customer_handoff": handoff})

    async def order_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        handoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="order_agent",
            operation=lambda: services.order_agent.run(case, context),
        )
        return Command(goto="coordinator_router", update={"order_handoff": handoff})

    async def payment_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        handoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="payment_agent",
            operation=lambda: services.payment_agent.run(case, context),
        )
        return Command(goto="coordinator_router", update={"payment_handoff": handoff})

    async def delivery_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        handoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="delivery_agent",
            operation=lambda: services.delivery_agent.run(case, context),
        )
        return Command(goto="coordinator_router", update={"delivery_handoff": handoff})

    async def policy_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        inputs = PolicyInputs(
            customer=state["customer_handoff"],
            order=state["order_handoff"],
            payment=state["payment_handoff"],
            delivery=state["delivery_handoff"],
        )
        handoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="policy_agent",
            operation=lambda: services.policy_agent.run(case, inputs, context),
        )
        return Command(goto="coordinator_router", update={"policy_handoff": handoff})

    async def assemble_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        customer = state["customer_handoff"].facts
        order = state["order_handoff"].facts
        payment = state["payment_handoff"].facts
        delivery = state["delivery_handoff"].facts
        policy = state["policy_handoff"].facts
        include_history = case.investigation_scope.include_customer_history
        include_products = case.investigation_scope.include_product_context

        output = CaseOutput(
            case_id=case.case_id,
            case_assessment=policy.case_assessment,
            affected_entities=AffectedEntities(
                order_ids=[order.order_id],
                item_ids=order.item_ids[:5],
                seller_ids=_stable_unique(order.seller_ids)[:3],
                payment_ids=payment.payment_ids[:5],
            ),
            customer_context=CustomerContext(
                customer_unique_id=customer.customer_unique_id,
                related_order_ids=customer.related_order_ids[:5] if include_history else [],
            ),
            product_context=ProductContext(
                product_ids=_stable_unique(order.product_ids)[:5]
                if include_products
                else [],
                category_names=_stable_unique(order.category_names)[:5]
                if include_products
                else [],
            ),
            delivery_analysis=delivery.analysis,
            payment_reconciliation=payment.reconciliation,
            root_cause_analysis=policy.root_cause_analysis,
            evidence_ids=policy.evidence_ids,
            financial_resolution=policy.financial_resolution,
            resolution_actions=policy.resolution_actions,
        )
        return Command(goto="coordinator_router", update={"draft_output": output})

    async def verifier_node(
        state: InvestigationState,
    ) -> Command[Literal["coordinator_router"]]:
        case = state["case"]
        handoff = await _execute_agent(
            services=services,
            case_id=case.case_id,
            agent_name="verifier_agent",
            operation=lambda: services.verifier_agent.run(
                case, state["draft_output"], context
            ),
        )
        services.trace.emit(
            "validation_result",
            case_id=case.case_id,
            producer="verifier_agent",
            consumer="coordinator_router",
            payload=handoff.facts.model_dump(mode="json"),
        )
        return Command(goto="coordinator_router", update={"verification_handoff": handoff})

    async def finalize_node(state: InvestigationState) -> dict[str, Any]:
        return {}

    async def fail_node(state: InvestigationState) -> dict[str, Any]:
        errors = state["verification_handoff"].facts.errors
        raise VerificationError("Router selected coordinator_fail: " + "; ".join(errors))

    graph = StateGraph(InvestigationState)
    graph.add_node("coordinator_intake", intake_node)
    graph.add_node("coordinator_router", router_node)
    graph.add_node("customer_agent", customer_node)
    graph.add_node("order_agent", order_node)
    graph.add_node("payment_agent", payment_node)
    graph.add_node("delivery_agent", delivery_node)
    graph.add_node("policy_agent", policy_node)
    graph.add_node("coordinator_assemble", assemble_node)
    graph.add_node("verifier_agent", verifier_node)
    graph.add_node("coordinator_finalize", finalize_node)
    graph.add_node("coordinator_fail", fail_node)

    graph.add_edge(START, "coordinator_intake")
    graph.add_edge("coordinator_intake", "coordinator_router")
    graph.add_edge("coordinator_finalize", END)
    return graph.compile()
