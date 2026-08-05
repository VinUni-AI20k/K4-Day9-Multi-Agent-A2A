from typing import TypedDict, Any, List, Dict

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
    agent_steps: List[str]
