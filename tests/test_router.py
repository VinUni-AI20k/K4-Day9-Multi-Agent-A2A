from __future__ import annotations

import pytest

from dispute_resolution.router import LLMRouterAgent
from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.case import CaseInput
from dispute_resolution.schemas.handoffs import RouterSnapshot
from tests.fakes import FakeModelRunner, FakeRepository


@pytest.mark.asyncio
async def test_router_agent_returns_the_structured_model_route(tmp_path, case_json):
    from dispute_resolution.observability.trace import JsonlTraceWriter

    trace = JsonlTraceWriter(tmp_path / "trace.jsonl")
    trace.start_run("router-test")
    context = AgentExecutionContext(
        run_id="router-test",
        repository=FakeRepository(),
        model_runner=FakeModelRunner(routes=["customer_agent"]),
        trace=trace,
    )
    handoff = await LLMRouterAgent().run(
        CaseInput.model_validate(case_json),
        RouterSnapshot(
            available_state_keys=[],
            route_history=[],
            verification_valid=None,
            verification_errors=[],
        ),
        context,
    )

    assert handoff.facts.next_node == "customer_agent"
    assert handoff.to_agent == "customer_agent"
