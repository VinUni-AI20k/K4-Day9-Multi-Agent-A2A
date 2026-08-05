import os
import json
import pandas as pd
from typing import TypedDict, Any, List, Optional, Dict
from pydantic import BaseModel, Field
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END

import tools

# Khởi tạo model GPT-4o-mini
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

# --- State Schema ---
class CaseState(TypedDict, total=False):
    case_id: str
    customer_request: Dict[str, Any]
    affected_entities: Dict[str, List[str]]
    customer_context: Dict[str, Any]
    product_context: Dict[str, List[str]]
    delivery_analysis: Dict[str, Any]
    payment_reconciliation: Dict[str, Any]
    root_cause_analysis: Dict[str, Any]
    case_assessment: Dict[str, Any]
    financial_resolution: Dict[str, Any]
    resolution_actions: List[str]
    evidence_ids: List[str]

# --- Schema for LLM Outputs ---
class CustomerContext(BaseModel):
    customer_unique_id: str
    related_order_ids: List[str] = Field(description="Max 5 related order ids, excluding current order id")

class OrderProductContext(BaseModel):
    item_ids: List[str] = Field(description="Max 5 item ids (format: order_id:order_item_id)")
    seller_ids: List[str] = Field(description="Max 3 seller ids")
    product_ids: List[str] = Field(description="Max 5 product ids")
    category_names: List[str] = Field(description="Max 5 category names")

class PaymentContext(BaseModel):
    item_total_brl: Optional[float]
    freight_total_brl: Optional[float]
    expected_total_brl: Optional[float]
    payment_total_brl: Optional[float]
    difference_brl: Optional[float]
    reconciled: Optional[bool]
    payment_types: List[str]
    payment_ids: List[str] = Field(description="Max 5 payment ids (format: order_id:sequential)")

class SellerHandoff(BaseModel):
    seller_id: str
    shipping_limit_at: Optional[str]
    handoff_variance_hours: Optional[float]
    late_handoff: bool

class DeliveryContext(BaseModel):
    delivered_at: Optional[str]
    estimated_delivery_at: Optional[str]
    carrier_handoff_at: Optional[str]
    delivery_variance_hours: Optional[float]
    seller_handoff_analysis: List[SellerHandoff]
    late_handoff_seller_ids: List[str]

class PolicyAssessment(BaseModel):
    primary_issue: str
    secondary_issues: List[str]
    case_status: str = Field(description="action_required or no_action")
    refund_brl: float
    actions: List[str]
    root_cause_code: str
    responsible_party_type: Optional[str]
    responsible_party_id: Optional[str]

# --- Agent Nodes ---

def coordinator_node(state: CaseState) -> CaseState:
    print(f"Coordinator: Received case {state['case_id']}")
    state['affected_entities'] = {
        'order_ids': [state['customer_request']['claimed_order_id']],
        'item_ids': [], 'seller_ids': [], 'payment_ids': []
    }
    return state

def customer_agent(state: CaseState) -> CaseState:
    print("Customer Agent running...")
    order_id = state['customer_request']['claimed_order_id']
    order_data = tools.get_order_data(order_id)
    
    if not order_data or pd.isna(order_data.get('customer_id')):
        state['customer_context'] = {'customer_unique_id': None, 'related_order_ids': []}
        return state
        
    customer_data = tools.get_customer_data(order_data['customer_id'])
    cust_unique_id = customer_data['customer_unique_id'] if customer_data else None
    all_orders = tools.get_customer_orders(cust_unique_id) if cust_unique_id else []
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a customer data analyst. Extract customer info. Format exactly as requested."),
        ("user", "Current Order ID: {order_id}\nCustomer Unique ID: {unique_id}\nAll Orders for this customer: {orders}")
    ])
    chain = prompt | llm.with_structured_output(CustomerContext)
    res = chain.invoke({"order_id": order_id, "unique_id": cust_unique_id, "orders": all_orders})
    
    state['customer_context'] = {
        'customer_unique_id': res.customer_unique_id,
        'related_order_ids': res.related_order_ids
    }
    return state

def order_product_agent(state: CaseState) -> CaseState:
    print("Order & Product Agent running...")
    order_id = state['customer_request']['claimed_order_id']
    items = tools.get_order_items(order_id)
    
    items_info = []
    for item in items:
        cat = tools.get_product_category(item['product_id'])
        items_info.append({
            "order_item_id": item['order_item_id'],
            "product_id": item['product_id'],
            "seller_id": item['seller_id'],
            "category": cat
        })
        
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a product data analyst. Extract unique product_ids, category_names, seller_ids, and create item_ids (order_id:order_item_id). Limit to 5 items, 3 sellers, 5 products, 5 categories."),
        ("user", "Order ID: {order_id}\nItems Data: {items_info}")
    ])
    chain = prompt | llm.with_structured_output(OrderProductContext)
    res = chain.invoke({"order_id": order_id, "items_info": items_info})
    
    state['affected_entities']['item_ids'] = res.item_ids
    state['affected_entities']['seller_ids'] = res.seller_ids
    state['product_context'] = {
        'product_ids': res.product_ids,
        'category_names': res.category_names
    }
    return state

def payment_agent(state: CaseState) -> CaseState:
    print("Payment Agent running...")
    order_id = state['customer_request']['claimed_order_id']
    items = tools.get_order_items(order_id)
    payments = tools.get_order_payments(order_id)
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a payment reconciliation agent. Calculate total item price, total freight, and expected total. Compare with total payments. Set reconciled to true if difference <= 0.10. Format payment_ids as order_id:payment_sequential."),
        ("user", "Order ID: {order_id}\nItems: {items}\nPayments: {payments}")
    ])
    chain = prompt | llm.with_structured_output(PaymentContext)
    res = chain.invoke({"order_id": order_id, "items": items, "payments": payments})
    
    state['affected_entities']['payment_ids'] = res.payment_ids
    state['payment_reconciliation'] = {
        "currency": "BRL",
        "item_total_brl": res.item_total_brl,
        "freight_total_brl": res.freight_total_brl,
        "expected_total_brl": res.expected_total_brl,
        "payment_total_brl": res.payment_total_brl,
        "difference_brl": res.difference_brl,
        "reconciled": res.reconciled,
        "payment_types": res.payment_types
    }
    return state

def delivery_agent(state: CaseState) -> CaseState:
    print("Delivery Agent running...")
    order_id = state['customer_request']['claimed_order_id']
    order_data = tools.get_order_data(order_id)
    items = tools.get_order_items(order_id)
    
    # Pre-format to string to help LLM
    order_info = {
        "delivered_at": str(order_data.get('order_delivered_customer_date')) if order_data else None,
        "estimated_delivery_at": str(order_data.get('order_estimated_delivery_date')) if order_data else None,
        "carrier_handoff_at": str(order_data.get('order_delivered_carrier_date')) if order_data else None,
    }
    items_limits = [{"seller_id": i['seller_id'], "shipping_limit_date": str(i['shipping_limit_date'])} for i in items]
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a delivery logistics agent. Calculate delivery variance hours (delivered_at - estimated_delivery_at) and seller handoff variance hours (carrier_handoff_at - earliest shipping_limit_date for each seller). Identify if late handoff occurred (>0). Use standard YYYY-MM-DD HH:MM:SS parsing."),
        ("user", "Order Info: {order_info}\nItems Shipping Limits: {items_limits}")
    ])
    chain = prompt | llm.with_structured_output(DeliveryContext)
    res = chain.invoke({"order_info": order_info, "items_limits": items_limits})
    
    state['delivery_analysis'] = res.dict()
    return state

def policy_agent(state: CaseState) -> CaseState:
    print("Policy Agent running...")
    order_id = state['customer_request']['claimed_order_id']
    order_data = tools.get_order_data(order_id)
    
    policy_text = """
    EC_POLICY_V2 Rules:
    1. canceled_order_paid: status=canceled & payment>0 -> platform/OLIST_PLATFORM -> full refund -> issue_full_refund (code: ORDER_CANCELED_AFTER_PAYMENT)
    2. unavailable_order_paid: status=unavailable & payment>0 -> platform/OLIST_PLATFORM -> full refund -> issue_full_refund (code: ORDER_UNAVAILABLE_AFTER_PAYMENT)
    3. late_delivery_seller: late delivery (>0) & late handoff seller -> seller/[seller_id] -> freight refund -> refund_freight, review_seller_handoff (code: SELLER_HANDOFF_AFTER_LIMIT)
    4. late_delivery_logistics: late delivery (>0) & no late seller -> logistics_provider/LOGISTICS_PROVIDER -> freight refund -> refund_freight, review_carrier_delay (code: CARRIER_DELIVERED_AFTER_ESTIMATE)
    5. valid_split_payment: >=2 payments & reconciled=true -> no refund -> explain_valid_split_payment (code: MULTIPLE_PAYMENTS_RECONCILED)
    6. unsupported_late_claim: delivery variance <=0 & reconciled=true -> no refund -> reject_late_refund (code: DELIVERY_WITHIN_ESTIMATE)
    
    Secondary issues (add if true):
    - multi_item_order: >=2 items
    - multi_seller_order: >=2 sellers
    - split_payment: >=2 payments
    - repeat_customer: has related_order_ids
    - multiple_categories: >=2 categories
    
    Actions: add verify_refund_completion if refund>0. add coordinate_multi_seller_case if multi_seller_order. add verify_payment_allocation if split_payment and NOT valid_split_payment.
    """
    
    context = {
        "order_status": order_data.get('order_status') if order_data else "",
        "payment": state.get('payment_reconciliation'),
        "delivery": state.get('delivery_analysis'),
        "items_count": len(state['affected_entities'].get('item_ids', [])),
        "sellers_count": len(state['affected_entities'].get('seller_ids', [])),
        "payments_count": len(state['affected_entities'].get('payment_ids', [])),
        "cats_count": len(state['product_context'].get('category_names', [])),
        "related_orders_count": len(state['customer_context'].get('related_order_ids', []))
    }
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are the Policy Agent. Apply EC_POLICY_V2 strictly based on the context. Return JSON assessment."),
        ("user", "Policy:\n{policy}\n\nContext:\n{context}")
    ])
    chain = prompt | llm.with_structured_output(PolicyAssessment)
    res = chain.invoke({"policy": policy_text, "context": context})
    
    state['case_assessment'] = {
        "primary_issue": res.primary_issue,
        "secondary_issues": res.secondary_issues,
        "case_status": res.case_status,
        "confidence": 0.95
    }
    state['financial_resolution'] = {
        "currency": "BRL",
        "recommended_refund_brl": round(res.refund_brl, 2)
    }
    state['resolution_actions'] = res.actions
    
    parties = []
    if res.responsible_party_type and res.responsible_party_id:
        parties.append({"party_type": res.responsible_party_type, "party_id": res.responsible_party_id})
        
    state['root_cause_analysis'] = {
        "ranked_causes": [{"cause_code": res.root_cause_code, "rank": 1}],
        "responsible_parties": parties
    }
    
    evs = [f"order:{order_id}"]
    evs.extend([f"item:{iid.split(':')[-1]}" if ":" not in iid else f"item:{iid}" for iid in state['affected_entities']['item_ids']])
    evs.extend([f"payment:{pid.split(':')[-1]}" if ":" not in pid else f"payment:{pid}" for pid in state['affected_entities']['payment_ids']])
    for rp in parties:
        if rp['party_type'] == 'seller':
            evs.append(f"seller:{rp['party_id']}")
    evs.append(f"policy:{res.root_cause_code}")
    state['evidence_ids'] = list(dict.fromkeys(evs))[:20]
    
    return state

# --- Graph Definition ---
workflow = StateGraph(CaseState)
workflow.add_node("coordinator", coordinator_node)
workflow.add_node("customer", customer_agent)
workflow.add_node("order_product", order_product_agent)
workflow.add_node("payment", payment_agent)
workflow.add_node("delivery", delivery_agent)
workflow.add_node("policy", policy_agent)

workflow.add_edge(START, "coordinator")
workflow.add_edge("coordinator", "customer")
workflow.add_edge("customer", "order_product")
workflow.add_edge("order_product", "payment")
workflow.add_edge("payment", "delivery")
workflow.add_edge("delivery", "policy")
workflow.add_edge("policy", END)

app = workflow.compile()
