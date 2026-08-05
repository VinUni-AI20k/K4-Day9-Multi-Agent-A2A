import json
from typing import Dict, Any

from src.contracts import (
    CaseState,
    CustomerContext,
    Handoff,
)

def run_customer_agent(state: CaseState) -> Dict[str, Any]:
    """
    CustomerAgent function that analyzes customer data.
    """
    bundle = state["bundle"]
    input_payload = state["input_payload"]
    ticket_id = input_payload.case_id
    include_history = input_payload.investigation_scope.include_customer_history

    if not bundle.found:
        context = CustomerContext(
            customer_unique_id=None,
            related_order_ids=[],
            is_repeat_customer=False
        )
    else:
        is_repeat = len(bundle.sibling_order_ids) >= 1
        related_ids = bundle.sibling_order_ids[:5] if include_history else []
        
        context = CustomerContext(
            customer_unique_id=bundle.customer_unique_id,
            related_order_ids=related_ids,
            is_repeat_customer=is_repeat
        )

    handoff = Handoff(
        ticket_id=ticket_id,
        from_agent="customer_agent",
        to_agent="policy_agent",
        question="What is the policy decision for this customer?",
        facts=context,
        evidence_ids=[],
        missing_or_conflicting=[],
        next_suggestion="Review customer history and apply relevant policy."
    )

    return {
        "customer": context,
        "handoffs": [handoff]
    }
