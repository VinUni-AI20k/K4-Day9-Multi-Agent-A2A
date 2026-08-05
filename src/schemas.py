"""Shared A2A contracts and deterministic value helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class InvestigationError(RuntimeError):
    """Raised when a case or source-data contract is invalid."""


@dataclass(frozen=True)
class AgentMessage:
    """A typed handoff between two agents.

    Payloads stay as dictionaries so they can be serialized directly into an
    audit trace, while sender/recipient/kind make the handoff explicit.
    """

    case_id: str
    sender: str
    recipient: str
    kind: str
    payload: dict[str, Any]


def parse_timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def round_2(value: Decimal | int | float | str) -> float:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return float(decimal_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def hours_between(later: str | None, earlier: str | None) -> float | None:
    return hours_between_datetimes(parse_timestamp(later), parse_timestamp(earlier))


def hours_between_datetimes(
    later_dt: datetime | None, earlier_dt: datetime | None
) -> float | None:
    if later_dt is None or earlier_dt is None:
        return None
    seconds = Decimal(str((later_dt - earlier_dt).total_seconds()))
    return round_2(seconds / Decimal("3600"))


def stable_unique(values: list[str], limit: int | None = None) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
            if limit is not None and len(result) >= limit:
                break
    return result


PrimaryIssue = Literal[
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
]


class CustomerRequest(StrictModel):
    language: str
    message: str
    claimed_order_id: str


class InvestigationScope(StrictModel):
    include_customer_history: bool
    include_product_context: bool


class InputCase(StrictModel):
    case_id: str = Field(pattern=r"^EC_\d{3}$")
    customer_request: CustomerRequest
    investigation_scope: InvestigationScope
    policy_version: Literal["EC_POLICY_V2"]


class CustomerAgentResult(StrictModel):
    customer_unique_id: str
    related_order_ids: list[str] = Field(max_length=5)
    repeat_customer: bool


class OrderProductAgentResult(StrictModel):
    order: dict[str, str]
    items: list[dict[str, str]]
    item_ids: list[str] = Field(max_length=5)
    seller_ids: list[str]
    product_ids: list[str]
    category_names: list[str]
    multi_item_order: bool
    multi_seller_order: bool
    multiple_categories: bool


class PaymentReconciliation(StrictModel):
    currency: Literal["BRL"]
    item_total_brl: float
    freight_total_brl: float
    expected_total_brl: float | None
    payment_total_brl: float
    difference_brl: float | None
    reconciled: bool | None
    payment_types: list[str]


class PaymentAgentResult(StrictModel):
    payments: list[dict[str, str]]
    analysis: PaymentReconciliation
    payment_row_count: int = Field(ge=0)
    split_payment: bool


class SellerHandoffAnalysis(StrictModel):
    seller_id: str
    shipping_limit_at: str | None
    handoff_variance_hours: float | None
    late_handoff: bool

    @field_validator("shipping_limit_at")
    @classmethod
    def validate_timestamp(cls, value: str | None) -> str | None:
        return _validate_timestamp(value)


class DeliveryAnalysis(StrictModel):
    delivered_at: str | None
    estimated_delivery_at: str | None
    carrier_handoff_at: str | None
    delivery_variance_hours: float | None
    seller_handoff_analysis: list[SellerHandoffAnalysis]
    late_handoff_seller_ids: list[str]

    @field_validator(
        "delivered_at", "estimated_delivery_at", "carrier_handoff_at"
    )
    @classmethod
    def validate_timestamps(cls, value: str | None) -> str | None:
        return _validate_timestamp(value)


class DeliveryAgentResult(StrictModel):
    analysis: DeliveryAnalysis
    is_late: bool


class ResponsibleParty(StrictModel):
    party_type: Literal["seller", "logistics_provider", "platform"]
    party_id: str


class PolicyAgentResult(StrictModel):
    primary_issue: PrimaryIssue
    secondary_issues: list[str]
    cause_code: str
    responsible_parties: list[ResponsibleParty] = Field(max_length=3)
    recommended_refund_brl: float = Field(ge=0)
    resolution_actions: list[str] = Field(max_length=5)


class CaseAssessment(StrictModel):
    primary_issue: PrimaryIssue
    secondary_issues: list[str]
    case_status: Literal["action_required", "no_action"]
    confidence: float = Field(ge=0.0, le=1.0)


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


class RankedCause(StrictModel):
    cause_code: str
    rank: int = Field(ge=1)


class RootCauseAnalysis(StrictModel):
    ranked_causes: list[RankedCause] = Field(max_length=3)
    responsible_parties: list[ResponsibleParty] = Field(max_length=3)


class FinancialResolution(StrictModel):
    currency: Literal["BRL"]
    recommended_refund_brl: float = Field(ge=0)


class FinalOutput(StrictModel):
    case_id: str = Field(pattern=r"^EC_\d{3}$")
    case_assessment: CaseAssessment
    affected_entities: AffectedEntities
    customer_context: CustomerContext
    product_context: ProductContext
    delivery_analysis: DeliveryAnalysis
    payment_reconciliation: PaymentReconciliation
    root_cause_analysis: RootCauseAnalysis
    evidence_ids: list[str] = Field(max_length=20)
    financial_resolution: FinancialResolution
    resolution_actions: list[str] = Field(max_length=5)


class TraceStep(StrictModel):
    agent: str
    status: Literal["success", "passed", "failed"]
    related_order_count: int | None = None
    item_count: int | None = None
    seller_count: int | None = None
    product_count: int | None = None
    payment_row_count: int | None = None
    payment_total_brl: float | None = None
    reconciled: bool | None = None
    delivery_variance_hours: float | None = None
    late_handoff_seller_count: int | None = None
    primary_issue: PrimaryIssue | None = None
    explanation: str | None = None
    model_warning: str | None = None
    error: str | None = None


class TraceEvent(StrictModel):
    case_id: str
    claimed_order_id: str
    policy_version: Literal["EC_POLICY_V2"]
    steps: list[TraceStep]


def _validate_timestamp(value: str | None) -> str | None:
    if value is not None:
        datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    return value
