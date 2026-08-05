from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from dispute_resolution.agents.protocols import PolicyInputs
from dispute_resolution.model import StructuredInvocation
from dispute_resolution.runtime import AgentExecutionContext
from dispute_resolution.schemas.case import (
    CaseAssessment,
    CaseInput,
    CaseStatus,
    DeliveryAnalysis,
    FinancialResolution,
    PaymentReconciliation,
    PrimaryIssue,
    RankedCause,
    ResolutionAction,
    RootCauseAnalysis,
    RootCauseCode,
)
from dispute_resolution.schemas.handoffs import (
    AgentCommentary,
    CustomerFacts,
    CustomerHandoff,
    DeliveryFacts,
    DeliveryHandoff,
    ModelUsage,
    OrderFacts,
    OrderHandoff,
    OrderItemFact,
    PaymentFacts,
    PaymentHandoff,
    PolicyFacts,
    PolicyHandoff,
    RouterHandoff,
    RouterSnapshot,
    RoutingDecision,
    VerificationFacts,
    VerificationHandoff,
)

STARTED = "2026-08-05T06:00:00.000+00:00"
COMPLETED = "2026-08-05T06:00:00.010+00:00"


class FakeRepository:
    def __init__(self) -> None:
        self.order_id = "order-001"

    def assert_order_exists(self, order_id: str) -> None:
        if order_id != self.order_id:
            raise KeyError(order_id)

    def get_customer_context(self, order_id: str) -> CustomerFacts:
        self.assert_order_exists(order_id)
        return CustomerFacts(
            customer_unique_id="customer-unique-001",
            related_order_ids=["related-order-001"],
        )

    def get_order_context(self, order_id: str) -> OrderFacts:
        self.assert_order_exists(order_id)
        return OrderFacts(
            order_id=order_id,
            order_status="delivered",
            item_facts=[
                OrderItemFact(
                    item_id=f"{order_id}:1",
                    order_item_id=1,
                    product_id="product-001",
                    seller_id="seller-001",
                    shipping_limit_at="2018-03-15 20:31:15",
                    price_brl=100.0,
                    freight_brl=10.0,
                    category_name="beleza_saude",
                )
            ],
            item_ids=[f"{order_id}:1"],
            seller_ids=["seller-001"],
            product_ids=["product-001"],
            category_names=["beleza_saude"],
        )

    def get_payment_context(self, order_id: str) -> PaymentFacts:
        self.assert_order_exists(order_id)
        return PaymentFacts(
            payment_ids=[f"{order_id}:1"],
            reconciliation=PaymentReconciliation(
                item_total_brl=100.0,
                freight_total_brl=10.0,
                expected_total_brl=110.0,
                payment_total_brl=110.0,
                difference_brl=0.0,
                reconciled=True,
                payment_types=["credit_card"],
            ),
        )

    def get_delivery_context(self, order_id: str) -> DeliveryFacts:
        self.assert_order_exists(order_id)
        return DeliveryFacts(
            analysis=DeliveryAnalysis(
                delivered_at="2018-03-20 12:00:00",
                estimated_delivery_at="2018-03-21 00:00:00",
                carrier_handoff_at="2018-03-15 18:00:00",
                delivery_variance_hours=-12.0,
                seller_handoff_analysis=[],
                late_handoff_seller_ids=[],
            )
        )


class FakeModelRunner:
    def __init__(self, routes: list[str] | None = None) -> None:
        self.calls: list[str] = []
        self.routes = routes or [
            "customer_agent",
            "order_agent",
            "payment_agent",
            "delivery_agent",
            "policy_agent",
            "coordinator_assemble",
            "verifier_agent",
            "coordinator_finalize",
        ]

    async def ainvoke(
        self,
        schema: type[BaseModel],
        *,
        system_prompt: str,
        facts: BaseModel | dict[str, Any],
    ) -> StructuredInvocation[Any]:
        self.calls.append(system_prompt)
        if schema is AgentCommentary:
            parsed = AgentCommentary(
                rationale_summary="Verified deterministic facts; no unsupported event added.",
                warnings=[],
            )
        elif schema is RoutingDecision:
            parsed = RoutingDecision(
                next_node=self.routes.pop(0),
                rationale_summary="Selected the next required investigation node.",
            )
        else:
            parsed = facts if isinstance(facts, schema) else schema.model_validate(facts)
        return StructuredInvocation(
            parsed=parsed,
            usage=ModelUsage(
                input_tokens=10,
                output_tokens=5,
                total_tokens=15,
                latency_ms=1.0,
            ),
        )


def _handoff_common(case: CaseInput, context: AgentExecutionContext) -> dict[str, Any]:
    return {
        "run_id": context.run_id,
        "case_id": case.case_id,
        "started_at": STARTED,
        "completed_at": COMPLETED,
    }


class FakeCustomerAgent:
    name = "customer_agent"

    async def run(self, case: CaseInput, context: AgentExecutionContext) -> CustomerHandoff:
        facts = context.repository.get_customer_context(case.customer_request.claimed_order_id)
        context.trace_tool_result(
            case_id=case.case_id,
            agent_name=self.name,
            tool_name="get_customer_context",
            facts=facts,
        )
        invocation = await context.model_runner.ainvoke(
            AgentCommentary, system_prompt=self.name, facts=facts
        )
        return CustomerHandoff(
            **_handoff_common(case, context),
            facts=facts,
            rationale_summary=invocation.parsed.rationale_summary,
            warnings=invocation.parsed.warnings,
            usage=invocation.usage,
        )


class FakeRouterAgent:
    name = "coordinator_router"

    async def run(
        self, case: CaseInput, snapshot: RouterSnapshot, context: AgentExecutionContext
    ) -> RouterHandoff:
        invocation = await context.model_runner.ainvoke(
            RoutingDecision, system_prompt=self.name, facts=snapshot
        )
        return RouterHandoff(
            run_id=context.run_id,
            case_id=case.case_id,
            to_agent=invocation.parsed.next_node,
            facts=invocation.parsed,
            rationale_summary=invocation.parsed.rationale_summary,
            started_at=STARTED,
            completed_at=COMPLETED,
            usage=invocation.usage,
        )


class FakeOrderAgent:
    name = "order_agent"

    def __init__(self, *, wrong_case_id: bool = False) -> None:
        self.wrong_case_id = wrong_case_id

    async def run(self, case: CaseInput, context: AgentExecutionContext) -> OrderHandoff:
        facts = context.repository.get_order_context(case.customer_request.claimed_order_id)
        context.trace_tool_result(
            case_id=case.case_id,
            agent_name=self.name,
            tool_name="get_order_context",
            facts=facts,
        )
        invocation = await context.model_runner.ainvoke(
            AgentCommentary, system_prompt=self.name, facts=facts
        )
        common = _handoff_common(case, context)
        if self.wrong_case_id:
            common["case_id"] = "EC_999"
        return OrderHandoff(
            **common,
            facts=facts,
            rationale_summary=invocation.parsed.rationale_summary,
            warnings=invocation.parsed.warnings,
            usage=invocation.usage,
        )


class FakePaymentAgent:
    name = "payment_agent"

    async def run(self, case: CaseInput, context: AgentExecutionContext) -> PaymentHandoff:
        facts = context.repository.get_payment_context(case.customer_request.claimed_order_id)
        context.trace_tool_result(
            case_id=case.case_id,
            agent_name=self.name,
            tool_name="get_payment_context",
            facts=facts,
        )
        invocation = await context.model_runner.ainvoke(
            AgentCommentary, system_prompt=self.name, facts=facts
        )
        return PaymentHandoff(
            **_handoff_common(case, context),
            facts=facts,
            rationale_summary=invocation.parsed.rationale_summary,
            warnings=invocation.parsed.warnings,
            usage=invocation.usage,
        )


class FakeDeliveryAgent:
    name = "delivery_agent"

    async def run(self, case: CaseInput, context: AgentExecutionContext) -> DeliveryHandoff:
        facts = context.repository.get_delivery_context(case.customer_request.claimed_order_id)
        context.trace_tool_result(
            case_id=case.case_id,
            agent_name=self.name,
            tool_name="get_delivery_context",
            facts=facts,
        )
        invocation = await context.model_runner.ainvoke(
            AgentCommentary, system_prompt=self.name, facts=facts
        )
        return DeliveryHandoff(
            **_handoff_common(case, context),
            facts=facts,
            rationale_summary=invocation.parsed.rationale_summary,
            warnings=invocation.parsed.warnings,
            usage=invocation.usage,
        )


class FakePolicyAgent:
    name = "policy_agent"

    async def run(
        self,
        case: CaseInput,
        inputs: PolicyInputs,
        context: AgentExecutionContext,
    ) -> PolicyHandoff:
        order_id = inputs.order.facts.order_id
        facts = PolicyFacts(
            case_assessment=CaseAssessment(
                primary_issue=PrimaryIssue.UNSUPPORTED_LATE_CLAIM,
                secondary_issues=[],
                case_status=CaseStatus.NO_ACTION,
                confidence=1.0,
            ),
            root_cause_analysis=RootCauseAnalysis(
                ranked_causes=[
                    RankedCause(cause_code=RootCauseCode.DELIVERY_WITHIN_ESTIMATE, rank=1)
                ],
                responsible_parties=[],
            ),
            evidence_ids=[
                f"order:{order_id}",
                f"item:{order_id}:1",
                f"payment:{order_id}:1",
                "policy:DELIVERY_WITHIN_ESTIMATE",
            ],
            financial_resolution=FinancialResolution(recommended_refund_brl=0.0),
            resolution_actions=[ResolutionAction.REJECT_LATE_REFUND],
        )
        invocation = await context.model_runner.ainvoke(
            AgentCommentary, system_prompt=self.name, facts=facts
        )
        return PolicyHandoff(
            **_handoff_common(case, context),
            facts=facts,
            evidence_ids=facts.evidence_ids,
            rationale_summary=invocation.parsed.rationale_summary,
            warnings=invocation.parsed.warnings,
            usage=invocation.usage,
        )


class FakeVerifierAgent:
    name = "verifier_agent"

    def __init__(self, *, valid: bool = True) -> None:
        self.valid = valid

    async def run(
        self,
        case: CaseInput,
        draft: Any,
        context: AgentExecutionContext,
    ) -> VerificationHandoff:
        facts = VerificationFacts(
            valid=self.valid,
            errors=[] if self.valid else ["forced verifier failure"],
            checked_evidence_ids=draft.evidence_ids,
        )
        invocation = await context.model_runner.ainvoke(
            AgentCommentary, system_prompt=self.name, facts=facts
        )
        return VerificationHandoff(
            **_handoff_common(case, context),
            facts=facts,
            rationale_summary=invocation.parsed.rationale_summary,
            warnings=invocation.parsed.warnings,
            usage=invocation.usage,
        )
