"""Small shared helpers for the six independently owned agent modules."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.handoffs import AgentCommentary, ModelUsage


def started_at() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def completed_at() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


async def request_commentary(
    *,
    context: AgentExecutionContext,
    agent_name: str,
    facts: Any,
    role_instruction: str,
) -> tuple[AgentCommentary, ModelUsage]:
    """Ask the model to explain deterministic facts without changing them."""

    invocation = await context.model_runner.ainvoke(
        AgentCommentary,
        system_prompt=(
            f"You are {agent_name}. {role_instruction} "
            "The supplied facts are authoritative. Return only a concise factual "
            "rationale and warnings; do not recalculate values or invent evidence."
        ),
        facts=facts,
    )
    return invocation.parsed, invocation.usage

