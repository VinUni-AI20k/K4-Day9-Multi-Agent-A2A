"""LLM-based Coordinator Router: the model chooses the next graph node."""

from __future__ import annotations

from datetime import UTC, datetime

from dispute_resolution.agents.protocols import RouterAgent
from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.case import CaseInput
from dispute_resolution.schemas.handoffs import (
    RouterHandoff,
    RouterSnapshot,
    RoutingDecision,
)


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class LLMRouterAgent(RouterAgent):
    """Routes from a structured LLM decision rather than Python if/else logic."""

    name = "coordinator_router"

    async def run(
        self, case: CaseInput, snapshot: RouterSnapshot, context: AgentExecutionContext
    ) -> RouterHandoff:
        started_at = _timestamp()
        invocation = await context.model_runner.ainvoke(
            RoutingDecision,
            system_prompt=(
                "You are the Coordinator Router Agent for an e-commerce dispute "
                "investigation. Select exactly one next node from the supplied "
                "schema. Use the state summary only. Collect Customer, Order, "
                "Payment, and Delivery handoffs before Policy; run Assemble after "
                "Policy; run Verifier after Assemble. After a valid verification, "
                "select coordinator_finalize. For a rejected result, select a "
                "repairing agent or coordinator_fail. Do not calculate business "
                "facts or invent missing handoffs."
            ),
            facts=snapshot,
        )
        return RouterHandoff(
            run_id=context.run_id,
            case_id=case.case_id,
            to_agent=invocation.parsed.next_node,
            facts=invocation.parsed,
            rationale_summary=invocation.parsed.rationale_summary,
            started_at=started_at,
            completed_at=_timestamp(),
            usage=invocation.usage,
        )
