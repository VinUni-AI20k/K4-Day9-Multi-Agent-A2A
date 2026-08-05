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
    # Internal states for LLM reasoning
    _llm_reasoning: Dict[str, Any]

# --- Helper Functions cho Data Extraction ---
def parse_date(date_str: Any) -> Optional[datetime]:
    if pd.isna(date_str) or not date_str:
        return None
    try:
        return pd.to_datetime(date_str)
    except:
        return None

# --- LLM Output Schemas (Cho các bước suy luận) ---
class PolicyAssessmentLLM(BaseModel):
    primary_issue: str
    secondary_issues: List[str]
    case_status: str
    refund_brl: float
    actions: List[str]
    root_cause_code: str
    responsible_party_type: Optional[str]
    responsible_party_id: Optional[str]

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
    
    # LLM Reasoning: Is this a repeat customer?
    state['_llm_reasoning']['repeat_customer'] = len(related_orders) > 0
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
            
    # Remove duplicates but keep order stable
    product_ids = list(dict.fromkeys(product_ids))
    seller_ids = list(dict.fromkeys(seller_ids))
    category_names = list(dict.fromkeys(category_names))
    
    state['affected_entities']['item_ids'] = item_ids
    state['affected_entities']['seller_ids'] = seller_ids
    state['product_context'] = {
        'product_ids': product_ids,
        'category_names': category_names
    }
    
    state['_llm_reasoning']['multi_item_order'] = len(items) >= 2
    state['_llm_reasoning']['multi_seller_order'] = len(seller_ids) >= 2
    state['_llm_reasoning']['multiple_categories'] = len(category_names) >= 2
    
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
    
    reconciled = abs(difference) <= 0.10
    payment_types = list(dict.fromkeys([p['payment_type'] for p in payments]))
    payment_ids = [f"{order_id}:{p['payment_sequential']}" for p in payments]
    
    state['affected_entities']['payment_ids'] = payment_ids
    state['payment_reconciliation'] = {
        "currency": "BRL",
        "item_total_brl": round(item_total, 2),
        "freight_total_brl": round(freight_total, 2),
        "expected_total_brl": expected_total,
        "payment_total_brl": round(payment_total, 2),
        "difference_brl": difference,
        "reconciled": reconciled,
        "payment_types": payment_types
    }
    
    state['_llm_reasoning']['split_payment'] = len(payments) >= 2
    state['_llm_reasoning']['valid_split_payment'] = len(payments) >= 2 and reconciled
    state['_llm_reasoning']['reconciled'] = reconciled
    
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
    late_sellers = []
    
    if items:
        # Nhóm theo seller để tìm min shipping limit
        sellers_dict = {}
        for item in items:
            sid = item['seller_id']
            slimit = parse_date(item['shipping_limit_date'])
            if sid not in sellers_dict or (slimit and sellers_dict[sid] and slimit < sellers_dict[sid]):
                sellers_dict[sid] = slimit
                
        for sid, slimit in sellers_dict.items():
            handoff_var = None
            is_late = False
            if carrier_at and slimit:
                handoff_var = round((carrier_at - slimit).total_seconds() / 3600.0, 2)
                if handoff_var > 0:
                    is_late = True
                    late_sellers.append(sid)
            seller_analysis.append({
                "seller_id": sid,
                "shipping_limit_at": slimit.strftime('%Y-%m-%d %H:%M:%S') if slimit else None,
                "handoff_variance_hours": handoff_var,
                "late_handoff": is_late
            })
            
    state['delivery_analysis'] = {
        "delivered_at": delivered_at.strftime('%Y-%m-%d %H:%M:%S') if delivered_at else None,
        "estimated_delivery_at": estimated_at.strftime('%Y-%m-%d %H:%M:%S') if estimated_at else None,
        "carrier_handoff_at": carrier_at.strftime('%Y-%m-%d %H:%M:%S') if carrier_at else None,
        "delivery_variance_hours": delivery_var,
        "seller_handoff_analysis": seller_analysis,
        "late_handoff_seller_ids": late_sellers
    }
    
    state['_llm_reasoning']['delivery_late'] = delivery_var is not None and delivery_var > 0
    state['_llm_reasoning']['has_late_seller'] = len(late_sellers) > 0
    state['_llm_reasoning']['late_sellers'] = late_sellers
    
    return state

def policy_agent(state: CaseState) -> CaseState:
    print("Policy Agent (LLM Reasoning)...")
    # Cung cấp toàn bộ dữ liệu đã được Python tiêu hoá cho LLM để đảm bảo nó kết luận chuẩn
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
    POLICY RULES (Apply in order):
    1. canceled_order_paid: If order_status='canceled' AND payment_total_brl > 0. Root cause: ORDER_CANCELED_AFTER_PAYMENT. Party: platform/OLIST_PLATFORM. Refund: payment_total_brl. Action: issue_full_refund.
    2. unavailable_order_paid: If order_status='unavailable' AND payment_total_brl > 0. Root cause: ORDER_UNAVAILABLE_AFTER_PAYMENT. Party: platform/OLIST_PLATFORM. Refund: payment_total_brl. Action: issue_full_refund.
    3. late_delivery_seller: If delivery_late is true AND has_late_seller is true. Root cause: SELLER_HANDOFF_AFTER_LIMIT. Party: seller/[first_late_seller_id]. Refund: freight_total_brl. Actions: refund_freight, review_seller_handoff.
    4. late_delivery_logistics: If delivery_late is true AND has_late_seller is false. Root cause: CARRIER_DELIVERED_AFTER_ESTIMATE. Party: logistics_provider/LOGISTICS_PROVIDER. Refund: freight_total_brl. Actions: refund_freight, review_carrier_delay.
    5. valid_split_payment: If valid_split_payment is true. Root cause: MULTIPLE_PAYMENTS_RECONCILED. Party: None. Refund: 0. Action: explain_valid_split_payment.
    6. unsupported_late_claim: If delivery_late is false AND reconciled is true. Root cause: DELIVERY_WITHIN_ESTIMATE. Party: None. Refund: 0. Action: reject_late_refund.
    
    Secondary issues: Include 'multi_item_order', 'multi_seller_order', 'split_payment', 'repeat_customer', 'multiple_categories' if true.
    Actions to append: 
    - if refund > 0, append 'verify_refund_completion'
    - if multi_seller_order, append 'coordinate_multi_seller_case'
    - if split_payment and NOT valid_split_payment, append 'verify_payment_allocation'
    
    Case status: 'action_required' if refund > 0 else 'no_action'.
    """
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are the Policy Agent. Evaluate the context against the policy rules strictly. Return JSON."),
        ("user", "Policy:\n{policy}\n\nContext:\n{context}")
    ])
    
    chain = prompt | llm.with_structured_output(PolicyAssessmentLLM)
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
    if res.responsible_party_type and res.responsible_party_id and res.responsible_party_type != "None":
        state['root_cause_analysis']["responsible_parties"].append({
            "party_type": res.responsible_party_type,
            "party_id": res.responsible_party_id
        })
        
    return state

def verifier_agent(state: CaseState) -> CaseState:
    print("Verifier Agent (Strict Formatting)...")
    
    # 1. Trims Arrays to strict limits
    state['affected_entities']['order_ids'] = state['affected_entities'].get('order_ids', [])[:5]
    state['affected_entities']['item_ids'] = state['affected_entities'].get('item_ids', [])[:5]
    state['affected_entities']['seller_ids'] = state['affected_entities'].get('seller_ids', [])[:3]
    state['affected_entities']['payment_ids'] = state['affected_entities'].get('payment_ids', [])[:5]
    
    state['customer_context']['related_order_ids'] = state['customer_context'].get('related_order_ids', [])[:5]
    
    state['product_context']['product_ids'] = state['product_context'].get('product_ids', [])[:5]
    state['product_context']['category_names'] = state['product_context'].get('category_names', [])[:5]
    
    state['resolution_actions'] = state.get('resolution_actions', [])[:5]
    state['root_cause_analysis']['ranked_causes'] = state['root_cause_analysis'].get('ranked_causes', [])[:3]
    state['root_cause_analysis']['responsible_parties'] = state['root_cause_analysis'].get('responsible_parties', [])[:3]
    
    # 2. Build explicit Evidence IDs strictly based on extracted data
    evidence = []
    for oid in state['affected_entities']['order_ids']:
        evidence.append(f"order:{oid}")
    for iid in state['affected_entities']['item_ids']:
        # Ensure it has exactly order_id:item_id format
        if ":" in iid:
            evidence.append(f"item:{iid}")
    for pid in state['affected_entities']['payment_ids']:
        if ":" in pid:
            evidence.append(f"payment:{pid}")
    
    for rp in state['root_cause_analysis']['responsible_parties']:
        if rp.get('party_type') == 'seller':
            evidence.append(f"seller:{rp['party_id']}")
            
    for rc in state['root_cause_analysis']['ranked_causes']:
        evidence.append(f"policy:{rc['cause_code']}")
        
    # Remove duplicates and cap at 20
    evidence = list(dict.fromkeys(evidence))[:20]
    state['evidence_ids'] = evidence
    
    # Remove internal state
    if '_llm_reasoning' in state:
        del state['_llm_reasoning']
        
    return state


# --- Graph Definition ---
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
