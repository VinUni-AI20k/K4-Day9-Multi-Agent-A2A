"""Strict schemas for the assignment input and final submission output."""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PrimaryIssue(str, Enum):
    CANCELED_ORDER_PAID = "canceled_order_paid"
    UNAVAILABLE_ORDER_PAID = "unavailable_order_paid"
    LATE_DELIVERY_SELLER = "late_delivery_seller"
    LATE_DELIVERY_LOGISTICS = "late_delivery_logistics"
    VALID_SPLIT_PAYMENT = "valid_split_payment"
    UNSUPPORTED_LATE_CLAIM = "unsupported_late_claim"


class SecondaryIssue(str, Enum):
    MULTI_ITEM_ORDER = "multi_item_order"
    MULTI_SELLER_ORDER = "multi_seller_order"
    SPLIT_PAYMENT = "split_payment"
    REPEAT_CUSTOMER = "repeat_customer"
    MULTIPLE_CATEGORIES = "multiple_categories"


class CaseStatus(str, Enum):
    ACTION_REQUIRED = "action_required"
    NO_ACTION = "no_action"


class RootCauseCode(str, Enum):
    SELLER_HANDOFF_AFTER_LIMIT = "SELLER_HANDOFF_AFTER_LIMIT"
    CARRIER_DELIVERED_AFTER_ESTIMATE = "CARRIER_DELIVERED_AFTER_ESTIMATE"
    ORDER_CANCELED_AFTER_PAYMENT = "ORDER_CANCELED_AFTER_PAYMENT"
    ORDER_UNAVAILABLE_AFTER_PAYMENT = "ORDER_UNAVAILABLE_AFTER_PAYMENT"
    MULTIPLE_PAYMENTS_RECONCILED = "MULTIPLE_PAYMENTS_RECONCILED"
    DELIVERY_WITHIN_ESTIMATE = "DELIVERY_WITHIN_ESTIMATE"


class PartyType(str, Enum):
    PLATFORM = "platform"
    SELLER = "seller"
    LOGISTICS_PROVIDER = "logistics_provider"


class ResolutionAction(str, Enum):
    ISSUE_FULL_REFUND = "issue_full_refund"
    REFUND_FREIGHT = "refund_freight"
    EXPLAIN_VALID_SPLIT_PAYMENT = "explain_valid_split_payment"
    REJECT_LATE_REFUND = "reject_late_refund"
    REVIEW_SELLER_HANDOFF = "review_seller_handoff"
    REVIEW_CARRIER_DELAY = "review_carrier_delay"
    VERIFY_REFUND_COMPLETION = "verify_refund_completion"
    COORDINATE_MULTI_SELLER_CASE = "coordinate_multi_seller_case"
    VERIFY_PAYMENT_ALLOCATION = "verify_payment_allocation"


class CustomerRequest(StrictModel):
    language: str
    message: str
    claimed_order_id: str


class InvestigationScope(StrictModel):
    include_customer_history: bool
    include_product_context: bool


class CaseInput(StrictModel):
    case_id: str = Field(pattern=r"^EC_\d{3}$")
    customer_request: CustomerRequest
    investigation_scope: InvestigationScope
    policy_version: Literal["EC_POLICY_V2"]


Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


class CaseAssessment(StrictModel):
    primary_issue: PrimaryIssue
    secondary_issues: list[SecondaryIssue]
    case_status: CaseStatus
    confidence: Confidence


class AffectedEntities(StrictModel):
    order_ids: list[str] = Field(max_length=5)
    item_ids: list[str] = Field(max_length=5)
    seller_ids: list[str] = Field(max_length=3)
    payment_ids: list[str] = Field(max_length=5)


class CustomerContext(StrictModel):
    customer_unique_id: str
    related_order_ids: list[str] = Field(max_length=5)


class ProductContext(StrictModel):
    product_ids: list[str] = Field(max_length=5)
    category_names: list[str] = Field(max_length=5)


class SellerHandoffAnalysis(StrictModel):
    seller_id: str
    shipping_limit_at: str | None
    handoff_variance_hours: float | None
    late_handoff: bool


class DeliveryAnalysis(StrictModel):
    delivered_at: str | None
    estimated_delivery_at: str | None
    carrier_handoff_at: str | None
    delivery_variance_hours: float | None
    seller_handoff_analysis: list[SellerHandoffAnalysis]
    late_handoff_seller_ids: list[str]


class PaymentReconciliation(StrictModel):
    currency: Literal["BRL"] = "BRL"
    item_total_brl: float
    freight_total_brl: float
    expected_total_brl: float | None
    payment_total_brl: float
    difference_brl: float | None
    reconciled: bool | None
    payment_types: list[str]


class RankedCause(StrictModel):
    cause_code: RootCauseCode
    rank: int = Field(ge=1, le=3)


class ResponsibleParty(StrictModel):
    party_type: PartyType
    party_id: str


class RootCauseAnalysis(StrictModel):
    ranked_causes: list[RankedCause] = Field(max_length=3)
    responsible_parties: list[ResponsibleParty] = Field(max_length=3)


class FinancialResolution(StrictModel):
    currency: Literal["BRL"] = "BRL"
    recommended_refund_brl: float = Field(ge=0.0)


class CaseOutput(StrictModel):
    case_id: str
    case_assessment: CaseAssessment
    affected_entities: AffectedEntities
    customer_context: CustomerContext
    product_context: ProductContext
    delivery_analysis: DeliveryAnalysis
    payment_reconciliation: PaymentReconciliation
    root_cause_analysis: RootCauseAnalysis
    evidence_ids: list[str] = Field(max_length=20)
    financial_resolution: FinancialResolution
    resolution_actions: list[ResolutionAction] = Field(max_length=5)
