"""
Shared contracts for the whole team.

RULE: If you need a new field, add it HERE first (PR to types.py).
      Do NOT invent parallel dict shapes in your module.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

# ---------------------------------------------------------------------------
# CSV row aliases (plain dicts from csv.DictReader)
# ---------------------------------------------------------------------------
OrderRow = dict[str, str]
ItemRow = dict[str, str]
PaymentRow = dict[str, str]
CustomerRow = dict[str, str]
ProductRow = dict[str, str]

# ---------------------------------------------------------------------------
# Input case (input/EC_XXX.json)
# ---------------------------------------------------------------------------
class CustomerRequest(TypedDict):
    language: str
    message: str
    claimed_order_id: str


class InvestigationScope(TypedDict):
    include_customer_history: bool
    include_product_context: bool


class CaseInput(TypedDict):
    case_id: str
    customer_request: CustomerRequest
    investigation_scope: InvestigationScope
    policy_version: str


# ---------------------------------------------------------------------------
# Domain agent outputs
# ---------------------------------------------------------------------------
class SellerHandoffEntry(TypedDict):
    seller_id: str
    shipping_limit_at: str | None
    handoff_variance_hours: float | None
    late_handoff: bool


class DeliveryResult(TypedDict):
    delivered_at: str | None
    estimated_delivery_at: str | None
    carrier_handoff_at: str | None
    delivery_variance_hours: float | None
    seller_handoff_analysis: list[SellerHandoffEntry]
    late_handoff_seller_ids: list[str]


class PaymentResult(TypedDict):
    currency: str
    item_total_brl: float | None
    freight_total_brl: float | None
    expected_total_brl: float | None
    payment_total_brl: float
    difference_brl: float | None
    reconciled: bool | None
    payment_types: list[str]


class CustomerResult(TypedDict):
    customer_unique_id: str | None
    related_order_ids: list[str]


class OrderProductResult(TypedDict):
    order_ids: list[str]
    item_ids: list[str]
    seller_ids: list[str]
    product_ids: list[str]
    category_names: list[str]


# ---------------------------------------------------------------------------
# Policy output (before final JSON assembly)
# ---------------------------------------------------------------------------
PrimaryIssue = Literal[
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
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


class RankedCause(TypedDict):
    cause_code: str
    rank: int


class ResponsibleParty(TypedDict):
    party_type: str
    party_id: str


class PolicyResult(TypedDict):
    primary_issue: PrimaryIssue
    secondary_issues: list[str]
    case_status: CaseStatus
    confidence: float
    ranked_causes: list[RankedCause]
    responsible_parties: list[ResponsibleParty]
    recommended_refund_brl: float
    resolution_actions: list[str]
    evidence_ids: list[str]


# ---------------------------------------------------------------------------
# Pipeline bundle (coordinator passes between agents)
# ---------------------------------------------------------------------------
class DomainBundle(TypedDict):
    case_input: CaseInput
    order: OrderRow
    items: list[ItemRow]
    payments: list[PaymentRow]
    customer: CustomerResult
    order_product: OrderProductResult
    delivery: DeliveryResult
    payment_recon: PaymentResult
    policy: PolicyResult


# ---------------------------------------------------------------------------
# Final output (output/EC_XXX.json) — mirrors README schema
# ---------------------------------------------------------------------------
class CaseAssessment(TypedDict):
    primary_issue: str
    secondary_issues: list[str]
    case_status: str
    confidence: float


class AffectedEntities(TypedDict):
    order_ids: list[str]
    item_ids: list[str]
    seller_ids: list[str]
    payment_ids: list[str]


class CustomerContext(TypedDict):
    customer_unique_id: str | None
    related_order_ids: list[str]


class ProductContext(TypedDict):
    product_ids: list[str]
    category_names: list[str]


class RootCauseAnalysis(TypedDict):
    ranked_causes: list[RankedCause]
    responsible_parties: list[ResponsibleParty]


class FinancialResolution(TypedDict):
    currency: str
    recommended_refund_brl: float


class CaseOutput(TypedDict):
    case_id: str
    case_assessment: CaseAssessment
    affected_entities: AffectedEntities
    customer_context: CustomerContext
    product_context: ProductContext
    delivery_analysis: DeliveryResult
    payment_reconciliation: PaymentResult
    root_cause_analysis: RootCauseAnalysis
    evidence_ids: list[str]
    financial_resolution: FinancialResolution
    resolution_actions: list[str]


# ---------------------------------------------------------------------------
# Trace (trace.jsonl — one JSON object per line)
# ---------------------------------------------------------------------------
class TraceEntry(TypedDict, total=False):
    case_id: str
    agent: str
    action: str
    input: dict[str, Any]
    output: dict[str, Any]
    ts: str
    error: str
