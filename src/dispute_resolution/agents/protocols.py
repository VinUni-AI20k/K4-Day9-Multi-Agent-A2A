"""Interfaces owned by the six domain-agent implementers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from dispute_resolution.schemas.case import CaseInput, CaseOutput
from dispute_resolution.schemas.handoffs import (
    CustomerHandoff,
    DeliveryHandoff,
    OrderHandoff,
    PaymentHandoff,
    PolicyHandoff,
    RouterHandoff,
    RouterSnapshot,
    VerificationHandoff,
)

if False:  # pragma: no cover - imports only used by static type checkers
    from dispute_resolution.runtime import AgentExecutionContext


@dataclass(frozen=True, slots=True)
class PolicyInputs:
    customer: CustomerHandoff
    order: OrderHandoff
    payment: PaymentHandoff
    delivery: DeliveryHandoff


class RouterAgent(Protocol):
    name: str

    async def run(
        self, case: CaseInput, snapshot: RouterSnapshot, context: "AgentExecutionContext"
    ) -> RouterHandoff: ...


class CustomerAgent(Protocol):
    name: str

    async def run(
        self, case: CaseInput, context: "AgentExecutionContext"
    ) -> CustomerHandoff: ...


class OrderAgent(Protocol):
    name: str

    async def run(
        self, case: CaseInput, context: "AgentExecutionContext"
    ) -> OrderHandoff: ...


class PaymentAgent(Protocol):
    name: str

    async def run(
        self, case: CaseInput, context: "AgentExecutionContext"
    ) -> PaymentHandoff: ...


class DeliveryAgent(Protocol):
    name: str

    async def run(
        self, case: CaseInput, context: "AgentExecutionContext"
    ) -> DeliveryHandoff: ...


class PolicyAgent(Protocol):
    name: str

    async def run(
        self,
        case: CaseInput,
        inputs: PolicyInputs,
        context: "AgentExecutionContext",
    ) -> PolicyHandoff: ...


class VerifierAgent(Protocol):
    name: str

    async def run(
        self,
        case: CaseInput,
        draft: CaseOutput,
        context: "AgentExecutionContext",
    ) -> VerificationHandoff: ...
