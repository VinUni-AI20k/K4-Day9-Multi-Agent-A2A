from __future__ import annotations

import pytest

from dispute_resolution.coordinator import Coordinator
from dispute_resolution.errors import HandoffContractError, VerificationError
from dispute_resolution.graph import build_graph
from tests.conftest import read_trace


@pytest.mark.asyncio
async def test_successful_graph_calls_all_six_agents(case_json, service_factory):
    services, model, trace = service_factory()
    coordinator = Coordinator(services)

    output = await coordinator.ainvoke_case(case_json)

    assert output.case_id == "EC_001"
    assert output.affected_entities.order_ids == ["order-001"]
    assert output.financial_resolution.recommended_refund_brl == 0.0
    assert sorted(
        call
        for call in model.calls
        if call in {"customer_agent", "delivery_agent", "order_agent", "payment_agent"}
    ) == [
        "customer_agent",
        "delivery_agent",
        "order_agent",
        "payment_agent",
    ]
    assert model.calls.count("policy_agent") == 1
    assert model.calls.count("verifier_agent") == 1
    assert model.calls.count("coordinator_router") == 8

    events = read_trace(trace)
    policy_start = next(
        index
        for index, event in enumerate(events)
        if event["event"] == "agent_started" and event["producer"] == "policy_agent"
    )
    domain_handoffs = [
        index
        for index, event in enumerate(events)
        if event["event"] == "handoff"
        and event["producer"]
        in {"customer_agent", "order_agent", "payment_agent", "delivery_agent"}
    ]
    assert len(domain_handoffs) == 4
    assert max(domain_handoffs) < policy_start
    router_targets = [
        event["payload"]["facts"]["next_node"]
        for event in events
        if event["event"] == "handoff"
        and event["producer"] == "coordinator_router"
    ]
    assert router_targets == [
        "customer_agent",
        "order_agent",
        "payment_agent",
        "delivery_agent",
        "policy_agent",
        "coordinator_assemble",
        "verifier_agent",
        "coordinator_finalize",
    ]
    assert events[-1]["event"] == "case_completed"


def test_compiled_graph_has_the_approved_nodes(service_factory):
    services, _, _ = service_factory()
    graph = build_graph(services).get_graph()
    assert {
        "coordinator_intake",
        "coordinator_router",
        "customer_agent",
        "order_agent",
        "payment_agent",
        "delivery_agent",
        "policy_agent",
        "coordinator_assemble",
        "verifier_agent",
        "coordinator_finalize",
        "coordinator_fail",
    }.issubset(graph.nodes)


@pytest.mark.asyncio
async def test_wrong_case_handoff_is_rejected(case_json, service_factory):
    services, _, trace = service_factory(wrong_case_id=True)
    with pytest.raises(HandoffContractError):
        await Coordinator(services).ainvoke_case(case_json)
    assert read_trace(trace)[-1]["event"] == "case_failed"


@pytest.mark.asyncio
async def test_verifier_is_a_hard_gate(case_json, service_factory):
    services, _, trace = service_factory(
        verifier_valid=False,
        routes=[
            "customer_agent",
            "order_agent",
            "payment_agent",
            "delivery_agent",
            "policy_agent",
            "coordinator_assemble",
            "verifier_agent",
            "coordinator_fail",
        ],
    )
    with pytest.raises(VerificationError, match="forced verifier failure"):
        await Coordinator(services).ainvoke_case(case_json)
    events = read_trace(trace)
    assert any(event["event"] == "validation_result" for event in events)
    assert events[-1]["event"] == "case_failed"
    assert not any(event["event"] == "case_completed" for event in events)
