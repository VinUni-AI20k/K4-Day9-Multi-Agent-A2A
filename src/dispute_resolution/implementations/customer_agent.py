"""Customer Agent: reads verified customer history via the repository only."""

from __future__ import annotations

from dispute_resolution.implementations.support import (
    completed_at,
    request_commentary,
    started_at,
)
from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.case import CaseInput
from dispute_resolution.schemas.handoffs import CustomerHandoff

_ROLE_INSTRUCTION = (
    "You review a customer's identity and related order history for a dispute "
    "investigation. The facts already contain the verified customer_unique_id "
    "and related_order_ids; never invent additional orders or claim repeat-"
    "customer status beyond what is listed."
)


class CustomerAgentImpl:
    name = "customer_agent"

    async def run(
        self, case: CaseInput, context: AgentExecutionContext
    ) -> CustomerHandoff:
        start = started_at()
        order_id = case.customer_request.claimed_order_id
        facts = context.repository.get_customer_context(order_id)
        context.trace_tool_result(
            case_id=case.case_id,
            agent_name=self.name,
            tool_name="get_customer_context",
            facts=facts,
        )
        commentary, usage = await request_commentary(
            context=context,
            agent_name=self.name,
            facts=facts,
            role_instruction=_ROLE_INSTRUCTION,
        )
        return CustomerHandoff(
            run_id=context.run_id,
            case_id=case.case_id,
            facts=facts,
            rationale_summary=commentary.rationale_summary,
            warnings=commentary.warnings,
            started_at=start,
            completed_at=completed_at(),
            usage=usage,
        )
