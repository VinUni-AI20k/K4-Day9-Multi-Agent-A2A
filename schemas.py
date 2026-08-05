from typing import List, Optional, Literal
from pydantic import BaseModel, Field

class CustomerGuardrail(BaseModel):
    repeat_customer: bool = Field(description="True if customer has > 0 related orders.")

class OrderGuardrail(BaseModel):
    multi_item_order: bool = Field(description="True if order has >= 2 items.")
    multi_seller_order: bool = Field(description="True if order has >= 2 distinct sellers.")
    multiple_categories: bool = Field(description="True if order has >= 2 distinct categories.")

class PaymentGuardrail(BaseModel):
    split_payment: bool = Field(description="True if order has >= 2 payments.")
    valid_split_payment: bool = Field(description="True if split_payment is True AND difference is <= 0.10.")
    reconciled: bool = Field(description="True if difference is <= 0.10.")

class DeliveryGuardrail(BaseModel):
    delivery_late: bool = Field(description="True if delivery_variance_hours > 0.")
    has_late_seller: bool = Field(description="True if any seller's handoff_variance_hours > 0.")

class RootCauseGuardrail(BaseModel):
    primary_issue: str = Field(description="The primary issue code (e.g. late_delivery_seller, unsupported_late_claim)")
    root_cause_code: str = Field(description="The root cause code (e.g. SELLER_HANDOFF_AFTER_LIMIT)")
    responsible_party: Literal['seller', 'platform', 'logistics_provider', 'none'] = Field(description="Who is responsible?")

class ResolutionGuardrail(BaseModel):
    refund_brl: float = Field(description="Refund amount in BRL. 0.0 if no refund.")
    case_status: str = Field(description="action_required if refund > 0 else no_action")
