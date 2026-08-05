"""Canonical executable contracts for K4 Day 09 dispute resolution.

Contract version: 1.0.0
Policy version: EC_POLICY_V2

This module is the shared boundary between datastore, domain agents, policy,
verifier, and LangGraph orchestration.  It intentionally contains schema and
interface invariants only; business decisions stay in policy/rules.py and
cross-source checks stay in the verifier.

Target runtime: Python 3.11 + Pydantic v2.
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


# ---------------------------------------------------------------------------
# Contract identity
# ---------------------------------------------------------------------------

CONTRACT_VERSION = "1.0.0"
POLICY_VERSION = "EC_POLICY_V2"


# ---------------------------------------------------------------------------
# Canonical enums / vocabularies from README + EC_POLICY_V2
# ---------------------------------------------------------------------------

PrimaryIssue = Literal[
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
]

SecondaryIssue = Literal[
    "multi_item_order",
    "multi_seller_order",
    "split_payment",
    "repeat_customer",
    "multiple_categories",
]

CaseStatus = Literal["action_required", "no_action"]

RootCauseCode = Literal[
    "SELLER_HANDOFF_AFTER_LIMIT",
    "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "ORDER_CANCELED_AFTER_PAYMENT",
    "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "MULTIPLE_PAYMENTS_RECONCILED",
    "DELIVERY_WITHIN_ESTIMATE",
]

PartyType = Literal["platform", "seller", "logistics_provider"]

ResolutionAction = Literal[
    "issue_full_refund",
    "refund_freight",
    "explain_valid_split_payment",
    "reject_late_refund",
    "review_seller_handoff",
    "review_carrier_delay",
    "verify_refund_completion",
    "coordinate_multi_seller_case",
    "verify_payment_allocation",
]

AgentName = Literal[
    "coordinator_agent",
    "customer_agent",
    "order_product_agent",
    "payment_agent",
    "delivery_agent",
    "policy_agent",
    "verifier_agent",
]

TraceEvent = Literal[
    "case_start",
    "datastore_load",
    "agent_start",
    "agent_end",
    "handoff",
    "policy_decision",
    "verify_pass",
    "verify_fail",
    "repair",
    "case_end",
    "error",
]


# ---------------------------------------------------------------------------
# Reusable scalar / collection constraints
# ---------------------------------------------------------------------------

TIMESTAMP_PATTERN = r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"
CASE_ID_PATTERN = r"^EC_\d{3}$"
ENTITY_ID_PATTERN = r"^[^:\s]+$"
COMPOSITE_ID_PATTERN = r"^[^:\s]+:\d+$"
EVIDENCE_ID_PATTERN = (
    r"^(?:"
    r"order:[^:\s]+|"
    r"item:[^:\s]+:\d+|"
    r"payment:[^:\s]+:\d+|"
    r"seller:[^:\s]+|"
    r"policy:(?:SELLER_HANDOFF_AFTER_LIMIT|CARRIER_DELIVERED_AFTER_ESTIMATE|"
    r"ORDER_CANCELED_AFTER_PAYMENT|ORDER_UNAVAILABLE_AFTER_PAYMENT|"
    r"MULTIPLE_PAYMENTS_RECONCILED|DELIVERY_WITHIN_ESTIMATE)"
    r")$"
)

NonEmptyStr = Annotated[str, StringConstraints(min_length=1)]
Timestamp = Annotated[str, StringConstraints(pattern=TIMESTAMP_PATTERN)]
CaseId = Annotated[str, StringConstraints(pattern=CASE_ID_PATTERN)]
EntityId = Annotated[str, StringConstraints(pattern=ENTITY_ID_PATTERN)]
CompositeId = Annotated[str, StringConstraints(pattern=COMPOSITE_ID_PATTERN)]
EvidenceId = Annotated[str, StringConstraints(pattern=EVIDENCE_ID_PATTERN)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
NonNegativeMoney = Annotated[float, Field(ge=0.0)]

OrderIds5 = Annotated[list[EntityId], Field(max_length=5)]
ItemIds5 = Annotated[list[CompositeId], Field(max_length=5)]
SellerIds3 = Annotated[list[EntityId], Field(max_length=3)]
PaymentIds5 = Annotated[list[CompositeId], Field(max_length=5)]
RelatedOrderIds5 = Annotated[list[EntityId], Field(max_length=5)]
ProductIds5 = Annotated[list[EntityId], Field(max_length=5)]
CategoryNames5 = Annotated[list[NonEmptyStr], Field(max_length=5)]
RankedCauses3 = Annotated[list["RankedCause"], Field(max_length=3)]
ResponsibleParties3 = Annotated[list["ResponsibleParty"], Field(max_length=3)]
EvidenceIds20 = Annotated[list[EvidenceId], Field(max_length=20)]
ResolutionActions5 = Annotated[list[ResolutionAction], Field(max_length=5)]


class ContractModel(BaseModel):
    """Base for every data object that crosses a component boundary."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        revalidate_instances="always",
        allow_inf_nan=False,
    )


# ---------------------------------------------------------------------------
# Input contract
# ---------------------------------------------------------------------------


class CustomerRequest(ContractModel):
    language: NonEmptyStr
    message: NonEmptyStr
    claimed_order_id: EntityId


class InvestigationScope(ContractModel):
    include_customer_history: bool
    include_product_context: bool


class CaseInput(ContractModel):
    case_id: CaseId
    customer_request: CustomerRequest
    investigation_scope: InvestigationScope
    policy_version: Literal["EC_POLICY_V2"]


# ---------------------------------------------------------------------------
# Datastore -> domain agents
# ---------------------------------------------------------------------------


class ItemRow(ContractModel):
    order_id: EntityId
    order_item_id: Annotated[int, Field(ge=1)]
    product_id: EntityId
    seller_id: EntityId
    shipping_limit_date: Timestamp
    price: float
    freight_value: float


class PaymentRow(ContractModel):
    order_id: EntityId
    payment_sequential: Annotated[int, Field(ge=1)]
    payment_type: NonEmptyStr
    payment_installments: NonNegativeInt
    payment_value: float


class OrderRow(ContractModel):
    order_id: EntityId
    customer_id: EntityId
    order_status: NonEmptyStr
    order_purchase_timestamp: Timestamp | None
    order_approved_at: Timestamp | None
    order_delivered_carrier_date: Timestamp | None
    order_delivered_customer_date: Timestamp | None
    order_estimated_delivery_date: Timestamp | None


class OrderBundle(ContractModel):
    """Joined source data only. No policy decision belongs in this model."""

    order_id: EntityId
    found: bool
    order: OrderRow | None
    customer_id: EntityId | None
    customer_unique_id: EntityId | None
    items: list[ItemRow]
    payments: list[PaymentRow]
    product_categories: dict[EntityId, str | None]
    sibling_order_ids: list[EntityId]


# ---------------------------------------------------------------------------
# Domain agent facts -> policy
# ---------------------------------------------------------------------------


class CustomerContext(ContractModel):
    customer_unique_id: EntityId | None
    related_order_ids: RelatedOrderIds5
    is_repeat_customer: bool


class OrderFacts(ContractModel):
    order_status: str | None
    item_ids: ItemIds5
    seller_ids: SellerIds3
    product_ids: ProductIds5
    category_names: CategoryNames5
    item_count: NonNegativeInt
    seller_count: NonNegativeInt
    category_count: NonNegativeInt
    item_total_brl: float | None
    freight_total_brl: float | None


class SellerHandoff(ContractModel):
    seller_id: EntityId
    shipping_limit_at: Timestamp | None
    handoff_variance_hours: float | None
    late_handoff: bool


class DeliveryAnalysis(ContractModel):
    delivered_at: Timestamp | None
    estimated_delivery_at: Timestamp | None
    carrier_handoff_at: Timestamp | None
    delivery_variance_hours: float | None
    # Deliberately uncapped: README limits affected_entities.seller_ids, not
    # this analytical list.
    seller_handoff_analysis: list[SellerHandoff]
    late_handoff_seller_ids: list[EntityId]
    is_late_delivery: bool


class PaymentReconciliation(ContractModel):
    currency: Literal["BRL"] = "BRL"
    item_total_brl: float | None
    freight_total_brl: float | None
    expected_total_brl: float | None
    payment_total_brl: float
    difference_brl: float | None
    reconciled: bool | None
    payment_types: list[NonEmptyStr]
    payment_ids: PaymentIds5
    payment_row_count: NonNegativeInt


# ---------------------------------------------------------------------------
# Agent-to-agent handoff
# ---------------------------------------------------------------------------


DomainFacts = CustomerContext | OrderFacts | PaymentReconciliation | DeliveryAnalysis


class Handoff(ContractModel):
    """A2A envelope; facts must be one complete contracted domain payload."""

    ticket_id: CaseId
    from_agent: AgentName
    to_agent: AgentName
    question: NonEmptyStr
    facts: DomainFacts
    evidence_ids: EvidenceIds20
    missing_or_conflicting: list[NonEmptyStr]
    next_suggestion: str


# ---------------------------------------------------------------------------
# Policy decision
# ---------------------------------------------------------------------------


class RankedCause(ContractModel):
    cause_code: RootCauseCode
    rank: Annotated[int, Field(ge=1, le=3)]


class ResponsibleParty(ContractModel):
    party_type: PartyType
    party_id: EntityId


class PolicyDecision(ContractModel):
    primary_issue: PrimaryIssue
    secondary_issues: list[SecondaryIssue]
    case_status: CaseStatus
    confidence: Confidence
    ranked_causes: RankedCauses3
    responsible_parties: ResponsibleParties3
    recommended_refund_brl: NonNegativeMoney
    resolution_actions: ResolutionActions5
    # Internal explanation only; CaseOutput intentionally has no rationale.
    rationale: str


# Resolve quoted aliases declared before their component classes.
PolicyDecision.model_rebuild()


# ---------------------------------------------------------------------------
# Submission output contract (exact README shape)
# ---------------------------------------------------------------------------


class CaseAssessment(ContractModel):
    primary_issue: PrimaryIssue
    secondary_issues: list[SecondaryIssue]
    case_status: CaseStatus
    confidence: Confidence


class AffectedEntities(ContractModel):
    order_ids: OrderIds5
    item_ids: ItemIds5
    seller_ids: SellerIds3
    payment_ids: PaymentIds5


class CustomerOutputContext(ContractModel):
    customer_unique_id: EntityId | None
    related_order_ids: RelatedOrderIds5


class ProductContext(ContractModel):
    product_ids: ProductIds5
    category_names: CategoryNames5


class SellerHandoffOutput(ContractModel):
    seller_id: EntityId
    shipping_limit_at: Timestamp | None
    handoff_variance_hours: float | None
    late_handoff: bool


class DeliveryOutput(ContractModel):
    delivered_at: Timestamp | None
    estimated_delivery_at: Timestamp | None
    carrier_handoff_at: Timestamp | None
    delivery_variance_hours: float | None
    seller_handoff_analysis: list[SellerHandoffOutput]
    late_handoff_seller_ids: list[EntityId]


class PaymentReconciliationOutput(ContractModel):
    currency: Literal["BRL"] = "BRL"
    item_total_brl: float | None
    freight_total_brl: float | None
    expected_total_brl: float | None
    payment_total_brl: float
    difference_brl: float | None
    reconciled: bool | None
    payment_types: list[NonEmptyStr]


class RootCauseAnalysis(ContractModel):
    ranked_causes: RankedCauses3
    responsible_parties: ResponsibleParties3


class FinancialResolution(ContractModel):
    currency: Literal["BRL"] = "BRL"
    recommended_refund_brl: NonNegativeMoney


class CaseOutput(ContractModel):
    """Exact per-case JSON artifact expected under output/EC_XXX.json."""

    case_id: CaseId
    case_assessment: CaseAssessment
    affected_entities: AffectedEntities
    customer_context: CustomerOutputContext
    product_context: ProductContext
    delivery_analysis: DeliveryOutput
    payment_reconciliation: PaymentReconciliationOutput
    root_cause_analysis: RootCauseAnalysis
    evidence_ids: EvidenceIds20
    financial_resolution: FinancialResolution
    resolution_actions: ResolutionActions5


# ---------------------------------------------------------------------------
# Trace contract
# ---------------------------------------------------------------------------


class TraceRecord(BaseModel):
    # Event-specific trace attributes are intentionally extensible; unlike the
    # agent/data interfaces, SYSTEM_DESIGN only specifies a common trace core.
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    ts: NonEmptyStr
    run_id: NonEmptyStr
    case_id: CaseId
    seq: NonNegativeInt
    event: TraceEvent
    from_agent: AgentName | None = None
    to_agent: AgentName | None = None
    question: str | None = None
    facts: dict | None = None
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    missing_or_conflicting: list[str] = Field(default_factory=list)
    next_suggestion: str | None = None
    latency_ms: Annotated[float, Field(ge=0.0)] | None = None
    model: str | None = None
    tokens_in: NonNegativeInt | None = None
    tokens_out: NonNegativeInt | None = None
    error: str | None = None


# ---------------------------------------------------------------------------
# LangGraph state
# ---------------------------------------------------------------------------


class CaseState(TypedDict, total=False):
    """Progressive graph state.

    Only case_id and input_payload are required at graph entry.  Parallel
    domain nodes write separate fact keys.  handoffs uses operator.add because
    all fan-out branches can append to that same key in one superstep.
    """

    case_id: CaseId
    input_payload: CaseInput
    bundle: OrderBundle
    customer: CustomerContext
    order_facts: OrderFacts
    payment: PaymentReconciliation
    delivery: DeliveryAnalysis
    decision: PolicyDecision
    handoffs: Annotated[list[Handoff], operator.add]
    verifier_errors: list[str]
    repair_round: Annotated[int, Field(ge=0, le=2)]
    final_output: CaseOutput


__all__ = [
    "CONTRACT_VERSION",
    "POLICY_VERSION",
    "CaseInput",
    "CustomerRequest",
    "InvestigationScope",
    "ItemRow",
    "PaymentRow",
    "OrderRow",
    "OrderBundle",
    "CustomerContext",
    "OrderFacts",
    "SellerHandoff",
    "DeliveryAnalysis",
    "PaymentReconciliation",
    "Handoff",
    "DomainFacts",
    "RankedCause",
    "ResponsibleParty",
    "PolicyDecision",
    "CaseAssessment",
    "AffectedEntities",
    "CustomerOutputContext",
    "ProductContext",
    "SellerHandoffOutput",
    "DeliveryOutput",
    "PaymentReconciliationOutput",
    "RootCauseAnalysis",
    "FinancialResolution",
    "CaseOutput",
    "TraceRecord",
    "CaseState",
]
