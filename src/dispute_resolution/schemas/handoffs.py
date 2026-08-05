"""Versioned, auditable contracts passed between graph nodes."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from dispute_resolution.config import HANDOFF_PROTOCOL_VERSION, MODEL_NAME
from dispute_resolution.schemas.case import (
    CaseAssessment,
    DeliveryAnalysis,
    FinancialResolution,
    PaymentReconciliation,
    ResolutionAction,
    RootCauseAnalysis,
    StrictModel,
)


class ModelUsage(StrictModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    latency_ms: float | None = Field(default=None, ge=0)


class AgentCommentary(StrictModel):
    """The only fields authored by the model; domain facts stay deterministic."""

    rationale_summary: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)


RouteTarget = Literal[
    "customer_agent",
    "order_agent",
    "payment_agent",
    "delivery_agent",
    "policy_agent",
    "coordinator_assemble",
    "verifier_agent",
    "coordinator_finalize",
    "coordinator_fail",
]


class RouterSnapshot(StrictModel):
    """State summary given to the Coordinator Router Agent, not routing code."""

    available_state_keys: list[str]
    route_history: list[str]
    verification_valid: bool | None
    verification_errors: list[str]


class RoutingDecision(StrictModel):
    next_node: RouteTarget
    rationale_summary: str = Field(min_length=1, max_length=2000)


class HandoffBase(StrictModel):
    protocol_version: Literal["1.0"] = HANDOFF_PROTOCOL_VERSION
    run_id: str
    case_id: str
    from_agent: str
    to_agent: str
    status: Literal["success"] = "success"
    model: Literal["gpt-4o-mini-2024-07-18"] = MODEL_NAME
    evidence_ids: list[str] = Field(default_factory=list)
    rationale_summary: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)
    started_at: str
    completed_at: str
    usage: ModelUsage = Field(default_factory=ModelUsage)


class CustomerFacts(StrictModel):
    customer_unique_id: str
    related_order_ids: list[str]


class CustomerHandoff(HandoffBase):
    from_agent: Literal["customer_agent"] = "customer_agent"
    to_agent: Literal["coordinator_router"] = "coordinator_router"
    facts: CustomerFacts


class OrderItemFact(StrictModel):
    item_id: str
    order_item_id: int = Field(ge=1)
    product_id: str
    seller_id: str
    shipping_limit_at: str | None
    price_brl: float = Field(ge=0)
    freight_brl: float = Field(ge=0)
    category_name: str | None


class OrderFacts(StrictModel):
    order_id: str
    order_status: str
    item_facts: list[OrderItemFact]
    item_ids: list[str]
    seller_ids: list[str]
    product_ids: list[str]
    category_names: list[str]


class OrderHandoff(HandoffBase):
    from_agent: Literal["order_agent"] = "order_agent"
    to_agent: Literal["coordinator_router"] = "coordinator_router"
    facts: OrderFacts


class PaymentFacts(StrictModel):
    payment_ids: list[str]
    reconciliation: PaymentReconciliation


class PaymentHandoff(HandoffBase):
    from_agent: Literal["payment_agent"] = "payment_agent"
    to_agent: Literal["coordinator_router"] = "coordinator_router"
    facts: PaymentFacts


class DeliveryFacts(StrictModel):
    analysis: DeliveryAnalysis


class DeliveryHandoff(HandoffBase):
    from_agent: Literal["delivery_agent"] = "delivery_agent"
    to_agent: Literal["coordinator_router"] = "coordinator_router"
    facts: DeliveryFacts


class PolicyFacts(StrictModel):
    case_assessment: CaseAssessment
    root_cause_analysis: RootCauseAnalysis
    evidence_ids: list[str] = Field(max_length=20)
    financial_resolution: FinancialResolution
    resolution_actions: list[ResolutionAction] = Field(max_length=5)


class PolicyHandoff(HandoffBase):
    from_agent: Literal["policy_agent"] = "policy_agent"
    to_agent: Literal["coordinator_router"] = "coordinator_router"
    facts: PolicyFacts


class VerificationFacts(StrictModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    checked_evidence_ids: list[str] = Field(default_factory=list)


class VerificationHandoff(HandoffBase):
    from_agent: Literal["verifier_agent"] = "verifier_agent"
    to_agent: Literal["coordinator_router"] = "coordinator_router"
    facts: VerificationFacts


class RouterHandoff(HandoffBase):
    from_agent: Literal["coordinator_router"] = "coordinator_router"
    to_agent: RouteTarget
    facts: RoutingDecision
