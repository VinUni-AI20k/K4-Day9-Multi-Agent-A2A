from __future__ import annotations

import json
from pathlib import Path

import pytest

from dispute_resolution.data import OlistDataRepository
from dispute_resolution.implementations.customer_agent import CustomerAgentImpl
from dispute_resolution.observability.trace import JsonlTraceWriter
from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.case import CaseInput
from tests.fakes import FakeModelRunner

ORDER_ID = "e481f51cbdc54678b7cc49136f2d6af7"


@pytest.fixture
def context(tmp_path: Path) -> AgentExecutionContext:
    trace = JsonlTraceWriter(tmp_path / "trace.jsonl")
    trace.start_run("run-test")
    return AgentExecutionContext(
        run_id="run-test",
        repository=OlistDataRepository(Path("data")),
        model_runner=FakeModelRunner(),
        trace=trace,
    )


@pytest.fixture
def case() -> CaseInput:
    return CaseInput.model_validate(
        {
            "case_id": "EC_001",
            "customer_request": {
                "language": "vi",
                "message": "Điều tra order",
                "claimed_order_id": ORDER_ID,
            },
            "investigation_scope": {
                "include_customer_history": True,
                "include_product_context": True,
            },
            "policy_version": "EC_POLICY_V2",
        }
    )


@pytest.mark.asyncio
async def test_customer_agent_returns_handoff_with_unchanged_repository_facts(
    case, context
):
    agent = CustomerAgentImpl()

    handoff = await agent.run(case, context)

    expected_facts = context.repository.get_customer_context(ORDER_ID)
    assert handoff.from_agent == "customer_agent"
    assert handoff.to_agent == "coordinator_router"
    assert handoff.run_id == "run-test"
    assert handoff.case_id == "EC_001"
    assert handoff.facts == expected_facts
    assert handoff.facts.related_order_ids == ["69923a4e07ce446644394df37a710286"]
    assert handoff.rationale_summary


@pytest.mark.asyncio
async def test_customer_agent_traces_the_tool_result(case, context, tmp_path):
    await CustomerAgentImpl().run(case, context)

    events = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    tool_events = [event for event in events if event["event"] == "tool_result"]
    assert len(tool_events) == 1
    assert tool_events[0]["payload"]["tool"] == "get_customer_context"
    assert tool_events[0]["producer"] == "customer_agent"
