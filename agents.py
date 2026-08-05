import os
import json
import pandas as pd
from typing import TypedDict, Any, List, Optional, Dict
from pydantic import BaseModel, Field
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END
from datetime import datetime

import tools

# Khởi tạo model LLM (Bắt buộc dùng LLM theo yêu cầu, <10B)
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
    _llm_reasoning: Dict[str, Any]

# --- Helper Functions ---
def parse_date(date_str: Any) -> Optional[datetime]:
    if pd.isna(date_str) or not date_str:
        return None
    try:
        return pd.to_datetime(date_str)
    except:
        return None

# --- Pydantic Guardrails ---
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

class PolicyGuardrail(BaseModel):
    primary_issue: str = Field(description="The primary issue code (e.g. late_delivery_seller, unsupported_late_claim)")
    root_cause_code: str = Field(description="The root cause code (e.g. SELLER_HANDOFF_AFTER_LIMIT)")
    responsible_party_type: Optional[str] = Field(description="platform, seller, logistics_provider, or None")
    responsible_party_id: Optional[str] = Field(description="ID of the responsible party, or OLIST_PLATFORM, LOGISTICS_PROVIDER, or None")
    refund_brl: float = Field(description="Refund amount in BRL. 0.0 if no refund.")
    case_status: str = Field(description="action_required if refund > 0 else no_action")
    actions: List[str] = Field(description="Ordered list of action codes")
    secondary_issues: List[str] = Field(description="Ordered list of secondary issues (e.g., multi_item_order, multi_seller_order, split_payment, repeat_customer, multiple_categories)")

# --- Agent Nodes ---
def coordinator_node(state: CaseState) -> CaseState:
    print(f"Coordinator: Processing {state['case_id']}")
    state['affected_entities'] = {
        'order_ids': [state['customer_request']['claimed_order_id']],
        'item_ids': [], 'seller_ids': [], 'payment_ids': []
    }
    state['_llm_reasoning'] = {}
    return state

def customer_agent(state: CaseState) -> CaseState:
    print("Customer Agent (Data + LLM)...")
    order_id = state['customer_request']['claimed_order_id']
    order_data = tools.get_order_data(order_id)
    
    cust_unique_id = None
    related_orders = []
    
    if order_data and not pd.isna(order_data.get('customer_id')):
        customer_data = tools.get_customer_data(order_data['customer_id'])
        if customer_data:
            cust_unique_id = customer_data['customer_unique_id']
            all_orders = tools.get_customer_orders(cust_unique_id)
            related_orders = [o for o in all_orders if o != order_id]

    state['customer_context'] = {
        'customer_unique_id': cust_unique_id,
        'related_order_ids': related_orders
    }
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "Evaluate if the customer has repeated orders. Reply strictly with structured output."),
        ("user", "Number of related past orders: {num_related}")
    ])
    chain = prompt | llm.with_structured_output(CustomerGuardrail)
    res = chain.invoke({"num_related": len(related_orders)})
    
    state['_llm_reasoning']['repeat_customer'] = res.repeat_customer
    state['_llm_reasoning']['order_status'] = order_data.get('order_status') if order_data else ""
    return state

def order_product_agent(state: CaseState) -> CaseState:
    print("Order & Product Agent (Data + LLM)...")
    order_id = state['customer_request']['claimed_order_id']
    items = tools.get_order_items(order_id)
    
    item_ids = []
    product_ids = []
    seller_ids = []
    category_names = []
    
    for item in items:
        iid = f"{order_id}:{item['order_item_id']}"
        item_ids.append(iid)
        product_ids.append(item['product_id'])
        seller_ids.append(item['seller_id'])
        
        cat = tools.get_product_category(item['product_id'])
        if cat:
            category_names.append(cat)
            
    product_ids = list(dict.fromkeys(product_ids))
    seller_ids = list(dict.fromkeys(seller_ids))
    category_names = list(dict.fromkeys(category_names))
    
    state['affected_entities']['item_ids'] = item_ids
    state['affected_entities']['seller_ids'] = seller_ids
    state['product_context'] = {
        'product_ids': product_ids,
        'category_names': category_names
    }
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "Evaluate order scale. Output boolean flags based on inputs."),
        ("user", "Total items: {num_items}. Total unique sellers: {num_sellers}. Total unique categories: {num_cats}.")
    ])
    chain = prompt | llm.with_structured_output(OrderGuardrail)
    res = chain.invoke({
        "num_items": len(items),
        "num_sellers": len(seller_ids),
        "num_cats": len(category_names)
    })
    
    state['_llm_reasoning']['multi_item_order'] = res.multi_item_order
    state['_llm_reasoning']['multi_seller_order'] = res.multi_seller_order
    state['_llm_reasoning']['multiple_categories'] = res.multiple_categories
    
    return state

def payment_agent(state: CaseState) -> CaseState:
    print("Payment Agent (Data + LLM)...")
    order_id = state['customer_request']['claimed_order_id']
    items = tools.get_order_items(order_id)
    payments = tools.get_order_payments(order_id)
    
    if not items:
        state['payment_reconciliation'] = {
            "currency": "BRL", "item_total_brl": None, "freight_total_brl": None,
            "expected_total_brl": None, "payment_total_brl": None,
            "difference_brl": None, "reconciled": None, "payment_types": []
        }
        state['_llm_reasoning']['split_payment'] = False
        state['_llm_reasoning']['valid_split_payment'] = False
        state['_llm_reasoning']['reconciled'] = False
        return state
        
    item_total = sum(float(i['price']) for i in items)
    freight_total = sum(float(i['freight_value']) for i in items)
    expected_total = round(item_total + freight_total, 2)
    
    payment_total = sum(float(p['payment_value']) for p in payments)
    difference = round(payment_total - expected_total, 2)
    
    payment_types = list(dict.fromkeys([p['payment_type'] for p in payments]))
    payment_ids = [f"{order_id}:{p['payment_sequential']}" for p in payments]
    
    state['affected_entities']['payment_ids'] = payment_ids
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "Evaluate payment conditions."),
        ("user", "Number of payments: {num_payments}. Absolute difference in BRL: {abs_diff}. Is difference <= 0.10?")
    ])
    chain = prompt | llm.with_structured_output(PaymentGuardrail)
    res = chain.invoke({
        "num_payments": len(payments),
        "abs_diff": abs(difference)
    })
    
    state['payment_reconciliation'] = {
        "currency": "BRL",
        "item_total_brl": round(item_total, 2),
        "freight_total_brl": round(freight_total, 2),
        "expected_total_brl": expected_total,
        "payment_total_brl": round(payment_total, 2),
        "difference_brl": difference,
        "reconciled": res.reconciled,
        "payment_types": payment_types
    }
    
    state['_llm_reasoning']['split_payment'] = res.split_payment
    state['_llm_reasoning']['valid_split_payment'] = res.valid_split_payment
    state['_llm_reasoning']['reconciled'] = res.reconciled
    
    return state

def delivery_agent(state: CaseState) -> CaseState:
    print("Delivery Agent (Data + LLM)...")
    order_id = state['customer_request']['claimed_order_id']
    order_data = tools.get_order_data(order_id)
    items = tools.get_order_items(order_id)
    
    delivered_at = parse_date(order_data.get('order_delivered_customer_date')) if order_data else None
    estimated_at = parse_date(order_data.get('order_estimated_delivery_date')) if order_data else None
    carrier_at = parse_date(order_data.get('order_delivered_carrier_date')) if order_data else None
    
    delivery_var = None
    if delivered_at and estimated_at:
        delivery_var = round((delivered_at - estimated_at).total_seconds() / 3600.0, 2)
        
    seller_analysis = []
    
    if items:
        sellers_dict = {}
        for item in items:
            sid = item['seller_id']
            slimit = parse_date(item['shipping_limit_date'])
            if sid not in sellers_dict or (slimit and sellers_dict[sid] and slimit < sellers_dict[sid]):
                sellers_dict[sid] = slimit
                
        for sid, slimit in sellers_dict.items():
            handoff_var = None
            if carrier_at and slimit:
                handoff_var = round((carrier_at - slimit).total_seconds() / 3600.0, 2)
            seller_analysis.append({
                "seller_id": sid,
                "shipping_limit_at": slimit.strftime('%Y-%m-%d %H:%M:%S') if slimit else None,
                "handoff_variance_hours": handoff_var,
                "late_handoff": (handoff_var is not None and handoff_var > 0)
            })
            
    # Send variables to LLM to determine delay responsibility
    max_handoff_var = max([s['handoff_variance_hours'] or 0 for s in seller_analysis]) if seller_analysis else 0
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "Evaluate delivery delays."),
        ("user", "delivery_variance_hours: {delivery_var}. max_handoff_variance_hours: {max_handoff_var}.")
    ])
    chain = prompt | llm.with_structured_output(DeliveryGuardrail)
    res = chain.invoke({
        "delivery_var": delivery_var if delivery_var is not None else -1.0,
        "max_handoff_var": max_handoff_var
    })
    
    late_sellers = [s['seller_id'] for s in seller_analysis if s['late_handoff']]
    
    state['delivery_analysis'] = {
        "delivered_at": delivered_at.strftime('%Y-%m-%d %H:%M:%S') if delivered_at else None,
        "estimated_delivery_at": estimated_at.strftime('%Y-%m-%d %H:%M:%S') if estimated_at else None,
        "carrier_handoff_at": carrier_at.strftime('%Y-%m-%d %H:%M:%S') if carrier_at else None,
        "delivery_variance_hours": delivery_var,
        "seller_handoff_analysis": seller_analysis,
        "late_handoff_seller_ids": late_sellers
    }
    
    state['_llm_reasoning']['delivery_late'] = res.delivery_late
    state['_llm_reasoning']['has_late_seller'] = res.has_late_seller
    state['_llm_reasoning']['late_sellers'] = late_sellers
    
    return state

def policy_agent(state: CaseState) -> CaseState:
    print("Policy Agent (LLM Reasoning)...")
    context_str = json.dumps({
        "order_status": state['_llm_reasoning']['order_status'],
        "payment_total_brl": state['payment_reconciliation'].get('payment_total_brl', 0) or 0,
        "freight_total_brl": state['payment_reconciliation'].get('freight_total_brl', 0) or 0,
        "delivery_late": state['_llm_reasoning']['delivery_late'],
        "has_late_seller": state['_llm_reasoning']['has_late_seller'],
        "late_sellers": state['_llm_reasoning']['late_sellers'],
        "reconciled": state['_llm_reasoning']['reconciled'],
        "valid_split_payment": state['_llm_reasoning']['valid_split_payment'],
        "multi_item_order": state['_llm_reasoning']['multi_item_order'],
        "multi_seller_order": state['_llm_reasoning']['multi_seller_order'],
        "split_payment": state['_llm_reasoning']['split_payment'],
        "repeat_customer": state['_llm_reasoning']['repeat_customer'],
        "multiple_categories": state['_llm_reasoning']['multiple_categories']
    }, indent=2)
    
    policy_str = """
    POLICY RULES (Apply exactly in this order to find primary_issue):
    1. canceled_order_paid: If order_status='canceled' AND payment_total_brl > 0. Root cause: ORDER_CANCELED_AFTER_PAYMENT. Party: platform / OLIST_PLATFORM. Refund: payment_total_brl. Action: issue_full_refund.
    2. unavailable_order_paid: If order_status='unavailable' AND payment_total_brl > 0. Root cause: ORDER_UNAVAILABLE_AFTER_PAYMENT. Party: platform / OLIST_PLATFORM. Refund: payment_total_brl. Action: issue_full_refund.
    3. late_delivery_seller: If delivery_late is true AND has_late_seller is true. Root cause: SELLER_HANDOFF_AFTER_LIMIT. Party: seller / [first_late_seller_id]. Refund: freight_total_brl. Actions: refund_freight, review_seller_handoff.
    4. late_delivery_logistics: If delivery_late is true AND has_late_seller is false. Root cause: CARRIER_DELIVERED_AFTER_ESTIMATE. Party: logistics_provider / LOGISTICS_PROVIDER. Refund: freight_total_brl. Actions: refund_freight, review_carrier_delay.
    5. valid_split_payment: If valid_split_payment is true. Root cause: MULTIPLE_PAYMENTS_RECONCILED. Party: None. Refund: 0. Action: explain_valid_split_payment.
    6. unsupported_late_claim: If delivery_late is false AND reconciled is true. Root cause: DELIVERY_WITHIN_ESTIMATE. Party: None. Refund: 0. Action: reject_late_refund.
    
    Secondary issues (Add sequentially if their boolean flag is true in the context):
    1. 'multi_item_order'
    2. 'multi_seller_order'
    3. 'split_payment'
    4. 'repeat_customer'
    5. 'multiple_categories'
    
    Supplementary Actions to APPEND after the main action (in this exact order):
    - if refund > 0, append 'verify_refund_completion'
    - if multi_seller_order, append 'coordinate_multi_seller_case'
    - if split_payment and NOT valid_split_payment, append 'verify_payment_allocation'
    
    Case status: 'action_required' if refund > 0 else 'no_action'.
    """
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are the strict Policy Agent. Map the context boolean flags exactly to the policy rules and return structured JSON."),
        ("user", "Policy:\n{policy}\n\nContext:\n{context}")
    ])
    
    chain = prompt | llm.with_structured_output(PolicyGuardrail)
    res = chain.invoke({"policy": policy_str, "context": context_str})
    
    state['case_assessment'] = {
        "primary_issue": res.primary_issue,
        "secondary_issues": res.secondary_issues,
        "case_status": res.case_status,
        "confidence": 0.95
    }
    state['financial_resolution'] = {
        "currency": "BRL",
        "recommended_refund_brl": res.refund_brl
    }
    state['resolution_actions'] = res.actions
    
    state['root_cause_analysis'] = {
        "ranked_causes": [{"cause_code": res.root_cause_code, "rank": 1}],
        "responsible_parties": []
    }
    
    # Clean up 'None' output from LLM
    if res.responsible_party_type and str(res.responsible_party_type).lower() != "none" \
       and res.responsible_party_id and str(res.responsible_party_id).lower() != "none":
        state['root_cause_analysis']["responsible_parties"].append({
            "party_type": res.responsible_party_type,
            "party_id": res.responsible_party_id
        })
        
    return state

def verifier_agent(state: CaseState) -> CaseState:
    print("Verifier Agent (Strict Formatting)...")
    
    # 1. Rebuild secondary_issues strictly to fix LLM array ordering hallucination
    expected_sec = []
    if state.get('_llm_reasoning', {}).get('multi_item_order'): expected_sec.append('multi_item_order')
    if state.get('_llm_reasoning', {}).get('multi_seller_order'): expected_sec.append('multi_seller_order')
    if state.get('_llm_reasoning', {}).get('split_payment'): expected_sec.append('split_payment')
    if state.get('_llm_reasoning', {}).get('repeat_customer'): expected_sec.append('repeat_customer')
    if state.get('_llm_reasoning', {}).get('multiple_categories'): expected_sec.append('multiple_categories')
    state['case_assessment']['secondary_issues'] = expected_sec

    # 2. Rebuild resolution_actions strictly to fix LLM array hallucination
    primary_issue = state['case_assessment'].get('primary_issue')
    expected_actions = []
    if primary_issue == 'canceled_order_paid': expected_actions.append('issue_full_refund')
    elif primary_issue == 'unavailable_order_paid': expected_actions.append('issue_full_refund')
    elif primary_issue == 'late_delivery_seller': expected_actions.extend(['refund_freight', 'review_seller_handoff'])
    elif primary_issue == 'late_delivery_logistics': expected_actions.extend(['refund_freight', 'review_carrier_delay'])
    elif primary_issue == 'valid_split_payment': expected_actions.append('explain_valid_split_payment')
    elif primary_issue == 'unsupported_late_claim': expected_actions.append('reject_late_refund')
    
    refund_brl = state['financial_resolution'].get('recommended_refund_brl', 0)
    if refund_brl > 0: expected_actions.append('verify_refund_completion')
    if state.get('_llm_reasoning', {}).get('multi_seller_order'): expected_actions.append('coordinate_multi_seller_case')
    if state.get('_llm_reasoning', {}).get('split_payment') and not state.get('_llm_reasoning', {}).get('valid_split_payment'):
        expected_actions.append('verify_payment_allocation')
        
    state['resolution_actions'] = expected_actions[:5]

    # Lắp evidence_ids
    evidences = []
    
    # 1. order
    for oid in state['affected_entities']['order_ids'][:5]:
        evidences.append(f"order:{oid}")
    
    # 2. items
    for iid in state['affected_entities']['item_ids'][:5]:
        evidences.append(f"item:{iid}")
        
    # 3. payments
    for pid in state['affected_entities']['payment_ids'][:5]:
        evidences.append(f"payment:{pid}")
        
    # 4. sellers
    for rparty in state['root_cause_analysis']['responsible_parties']:
        if rparty['party_type'] == 'seller':
            evidences.append(f"seller:{rparty['party_id']}")
            
    # 5. policy
    if state['root_cause_analysis']['ranked_causes']:
        rc = state['root_cause_analysis']['ranked_causes'][0]['cause_code']
        evidences.append(f"policy:{rc}")
        
    # Deduplicate while preserving order
    state['evidence_ids'] = list(dict.fromkeys(evidences))[:20]
    
    # Cắt mảng theo constraints
    state['affected_entities']['order_ids'] = state['affected_entities']['order_ids'][:5]
    state['affected_entities']['item_ids'] = state['affected_entities']['item_ids'][:5]
    state['affected_entities']['seller_ids'] = state['affected_entities']['seller_ids'][:3]
    state['affected_entities']['payment_ids'] = state['affected_entities']['payment_ids'][:5]
    
    if state['customer_context'].get('related_order_ids'):
        state['customer_context']['related_order_ids'] = state['customer_context']['related_order_ids'][:5]
        
    if state['product_context'].get('product_ids'):
        state['product_context']['product_ids'] = state['product_context']['product_ids'][:5]
    if state['product_context'].get('category_names'):
        state['product_context']['category_names'] = state['product_context']['category_names'][:5]
        
    state['root_cause_analysis']['ranked_causes'] = state['root_cause_analysis']['ranked_causes'][:3]
    state['root_cause_analysis']['responsible_parties'] = state['root_cause_analysis']['responsible_parties'][:3]
    
    return state

# --- Graph Workflow ---
workflow = StateGraph(CaseState)

workflow.add_node("coordinator", coordinator_node)
workflow.add_node("customer", customer_agent)
workflow.add_node("order_product", order_product_agent)
workflow.add_node("payment", payment_agent)
workflow.add_node("delivery", delivery_agent)
workflow.add_node("policy", policy_agent)
workflow.add_node("verifier", verifier_agent)

workflow.add_edge(START, "coordinator")
workflow.add_edge("coordinator", "customer")
workflow.add_edge("customer", "order_product")
workflow.add_edge("order_product", "payment")
workflow.add_edge("payment", "delivery")
workflow.add_edge("delivery", "policy")
workflow.add_edge("policy", "verifier")
workflow.add_edge("verifier", END)

app = workflow.compile()
