"""Shared contracts for the dispute-resolution pipeline."""
from __future__ import annotations
from typing import Optional, Literal
from pydantic import BaseModel, ConfigDict, Field

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
class ItemRow(StrictModel):
    order_id:str; order_item_id:int; product_id:str; seller_id:str; shipping_limit_date:Optional[str]; price:float; freight_value:float
class PaymentRow(StrictModel):
    order_id:str; payment_sequential:int; payment_type:str; payment_installments:int; payment_value:float
class OrderRow(StrictModel):
    order_id:str; customer_id:str; order_status:str; order_purchase_timestamp:Optional[str]=None; order_approved_at:Optional[str]=None; order_delivered_carrier_date:Optional[str]=None; order_delivered_customer_date:Optional[str]=None; order_estimated_delivery_date:Optional[str]=None
class OrderBundle(StrictModel):
    order_id:str; found:bool; order:Optional[OrderRow]=None; customer_id:Optional[str]=None; customer_unique_id:Optional[str]=None; items:list[ItemRow]=Field(default_factory=list); payments:list[PaymentRow]=Field(default_factory=list); product_categories:dict[str,Optional[str]]=Field(default_factory=dict); sibling_order_ids:list[str]=Field(default_factory=list)
class CustomerContext(StrictModel): customer_unique_id:Optional[str]=None; related_order_ids:list[str]=Field(default_factory=list); is_repeat_customer:bool=False
class OrderFacts(StrictModel):
    order_status:Optional[str]=None; item_ids:list[str]=Field(default_factory=list); seller_ids:list[str]=Field(default_factory=list); product_ids:list[str]=Field(default_factory=list); category_names:list[str]=Field(default_factory=list); item_count:int=0; seller_count:int=0; category_count:int=0; item_total_brl:Optional[float]=None; freight_total_brl:Optional[float]=None
class SellerHandoff(StrictModel): seller_id:str; shipping_limit_at:Optional[str]=None; handoff_variance_hours:Optional[float]=None; late_handoff:bool=False
class DeliveryAnalysis(StrictModel):
    delivered_at:Optional[str]=None; estimated_delivery_at:Optional[str]=None; carrier_handoff_at:Optional[str]=None; delivery_variance_hours:Optional[float]=None; seller_handoff_analysis:list[SellerHandoff]=Field(default_factory=list); late_handoff_seller_ids:list[str]=Field(default_factory=list); is_late_delivery:bool=False
class PaymentReconciliation(StrictModel):
    currency:str="BRL"; item_total_brl:Optional[float]=None; freight_total_brl:Optional[float]=None; expected_total_brl:Optional[float]=None; payment_total_brl:float=0.0; difference_brl:Optional[float]=None; reconciled:Optional[bool]=None; payment_types:list[str]=Field(default_factory=list); payment_ids:list[str]=Field(default_factory=list); payment_row_count:int=0
class RankedCause(StrictModel): cause_code:str; rank:int
class ResponsibleParty(StrictModel): party_type:str; party_id:str
class PolicyDecision(StrictModel):
    primary_issue:str; secondary_issues:list[str]; case_status:str; confidence:float; ranked_causes:list[RankedCause]; responsible_parties:list[ResponsibleParty]; recommended_refund_brl:float; resolution_actions:list[str]; rationale:str=""
class Handoff(StrictModel): ticket_id:str; from_agent:str; to_agent:str; question:str; facts:dict; evidence_ids:list[str]; missing_or_conflicting:list[str]=Field(default_factory=list); next_suggestion:str=""
class CaseAssessmentOutput(StrictModel):
    primary_issue: Literal['canceled_order_paid','unavailable_order_paid','late_delivery_seller','late_delivery_logistics','valid_split_payment','unsupported_late_claim']
    secondary_issues: list[Literal['multi_item_order','multi_seller_order','split_payment','repeat_customer','multiple_categories']]
    case_status: Literal['action_required','no_action']
    confidence: float
class AffectedEntitiesOutput(StrictModel):
    order_ids:list[str]; item_ids:list[str]; seller_ids:list[str]; payment_ids:list[str]
class CustomerContextOutput(StrictModel): customer_unique_id:Optional[str]; related_order_ids:list[str]
class ProductContextOutput(StrictModel): product_ids:list[str]; category_names:list[str]
class DeliveryOutput(StrictModel):
    delivered_at:Optional[str]; estimated_delivery_at:Optional[str]; carrier_handoff_at:Optional[str]; delivery_variance_hours:Optional[float]; seller_handoff_analysis:list[SellerHandoff]; late_handoff_seller_ids:list[str]
class PaymentOutput(StrictModel):
    currency:Literal['BRL']; item_total_brl:Optional[float]; freight_total_brl:Optional[float]; expected_total_brl:Optional[float]; payment_total_brl:float; difference_brl:Optional[float]; reconciled:Optional[bool]; payment_types:list[str]
class RootCauseOutput(StrictModel): ranked_causes:list[RankedCause]; responsible_parties:list[ResponsibleParty]
class FinancialOutput(StrictModel): currency:Literal['BRL']; recommended_refund_brl:float
class OutputCase(StrictModel):
    case_id:str; case_assessment:CaseAssessmentOutput; affected_entities:AffectedEntitiesOutput; customer_context:CustomerContextOutput; product_context:ProductContextOutput; delivery_analysis:DeliveryOutput; payment_reconciliation:PaymentOutput; root_cause_analysis:RootCauseOutput; evidence_ids:list[str]; financial_resolution:FinancialOutput; resolution_actions:list[str]
