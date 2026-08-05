"""Runtime-only dependencies injected into the compiled graph."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dispute_resolution.agents.protocols import (
    CustomerAgent,
    DeliveryAgent,
    OrderAgent,
    PaymentAgent,
    PolicyAgent,
    RouterAgent,
    VerifierAgent,
)
from dispute_resolution.data.protocol import DataRepository
from dispute_resolution.model import ModelRunner
from dispute_resolution.observability.trace import JsonlTraceWriter


@dataclass(frozen=True, slots=True)
class AgentExecutionContext:
    run_id: str
    repository: DataRepository
    model_runner: ModelRunner
    trace: JsonlTraceWriter

    def trace_tool_result(
        self, *, case_id: str, agent_name: str, tool_name: str, facts: Any
    ) -> None:
        self.trace.emit(
            "tool_result",
            case_id=case_id,
            producer=agent_name,
            consumer=agent_name,
            payload={"tool": tool_name, "facts": facts},
        )


@dataclass(frozen=True, slots=True)
class RuntimeServices:
    run_id: str
    repository: DataRepository
    model_runner: ModelRunner
    trace: JsonlTraceWriter
    router_agent: RouterAgent
    customer_agent: CustomerAgent
    order_agent: OrderAgent
    payment_agent: PaymentAgent
    delivery_agent: DeliveryAgent
    policy_agent: PolicyAgent
    verifier_agent: VerifierAgent

    def context(self) -> AgentExecutionContext:
        return AgentExecutionContext(
            run_id=self.run_id,
            repository=self.repository,
            model_runner=self.model_runner,
            trace=self.trace,
        )
