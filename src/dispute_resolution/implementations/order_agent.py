"""Order Agent: reads verified item/seller/product/category facts for the order."""

from __future__ import annotations

from dispute_resolution.implementations.support import (
    completed_at,
    request_commentary,
    started_at,
)
from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.case import CaseInput
from dispute_resolution.schemas.handoffs import OrderHandoff

_ROLE_INSTRUCTION = (
    "You review the disputed order's composition — items, sellers, products and "
    "categories. The facts already contain verified prices and item-level data; "
    "never recalculate totals or invent items/sellers not present in the facts."
)


class OrderAgentImpl:
    name = "order_agent"

    async def run(
        self, case: CaseInput, context: AgentExecutionContext
    ) -> OrderHandoff:
        start = started_at()
        order_id = case.customer_request.claimed_order_id
        facts = context.repository.get_order_context(order_id)
        context.trace_tool_result(
            case_id=case.case_id,
            agent_name=self.name,
            tool_name="get_order_context",
            facts=facts,
        )
        commentary, usage = await request_commentary(
            context=context,
            agent_name=self.name,
            facts=facts,
            role_instruction=_ROLE_INSTRUCTION,
        )
        return OrderHandoff(
            run_id=context.run_id,
            case_id=case.case_id,
            facts=facts,
            rationale_summary=commentary.rationale_summary,
            warnings=commentary.warnings,
            started_at=start,
            completed_at=completed_at(),
            usage=usage,
        )
