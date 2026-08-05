import operator
from typing import Dict, Any
from src.contracts import CaseState, OrderFacts, Handoff

def run_order_product_agent(state: CaseState) -> Dict[str, Any]:
    """OrderProductAgent function that analyzes order, items, sellers, products, categories."""
    bundle = state.get("bundle")
    input_payload = state["input_payload"]
    case_id = input_payload.case_id

    if not bundle or not bundle.found:
        facts = OrderFacts(
            order_status=None,
            item_ids=[],
            seller_ids=[],
            product_ids=[],
            category_names=[],
            item_count=0,
            seller_count=0,
            category_count=0,
            item_total_brl=None,
            freight_total_brl=None
        )
        handoff = Handoff(
            ticket_id=case_id,
            from_agent="order_product_agent",
            to_agent="policy_agent",
            question="Order not found.",
            facts=facts,
            evidence_ids=[],
            missing_or_conflicting=[],
            next_suggestion="Proceed to policy with empty order facts."
        )
        return {"order_facts": facts, "handoffs": [handoff]}
    
    order_status = bundle.order.order_status if bundle.order else None
    
    item_ids_all = [f"{bundle.order_id}:{it.order_item_id}" for it in bundle.items]
    item_count = len(bundle.items)
    item_ids = item_ids_all[:5]
    
    seller_ids_all = list(dict.fromkeys(it.seller_id for it in bundle.items))
    seller_count = len(seller_ids_all)
    seller_ids = seller_ids_all[:3]
    
    product_ids_all = list(dict.fromkeys(it.product_id for it in bundle.items))
    product_ids = product_ids_all[:5]
    
    cat_names_all = list(dict.fromkeys(
        bundle.product_categories.get(it.product_id)
        for it in bundle.items
        if bundle.product_categories.get(it.product_id)
    ))
    category_count = len(cat_names_all)
    category_names = cat_names_all[:5]
    
    item_total_brl = round(sum(it.price for it in bundle.items), 2) if bundle.items else None
    freight_total_brl = round(sum(it.freight_value for it in bundle.items), 2) if bundle.items else None
    
    facts = OrderFacts(
        order_status=order_status,
        item_ids=item_ids,
        seller_ids=seller_ids,
        product_ids=product_ids,
        category_names=category_names,
        item_count=item_count,
        seller_count=seller_count,
        category_count=category_count,
        item_total_brl=item_total_brl,
        freight_total_brl=freight_total_brl
    )
    
    evidence_ids = [f"order:{bundle.order_id}"] + [f"item:{i_id}" for i_id in item_ids]
    
    handoff = Handoff(
        ticket_id=case_id,
        from_agent="order_product_agent",
        to_agent="policy_agent",
        question="Order and product facts extracted.",
        facts=facts,
        evidence_ids=evidence_ids,
        missing_or_conflicting=[],
        next_suggestion="Apply policy rules for items and sellers."
    )
    
    return {"order_facts": facts, "handoffs": [handoff]}
