"""Customer agent — OWNED BY PERSON A."""

from __future__ import annotations

from src.agents.base import TraceLogger
from src.data.repository import OlistRepositoryProtocol
from src.domain.customer import analyze_customer
from src.types import CaseInput, CustomerResult, OrderRow


def run_customer_agent(
    repo: OlistRepositoryProtocol,
    case_input: CaseInput,
    order: OrderRow,
    trace: TraceLogger,
) -> CustomerResult:
    customer_id = order["customer_id"]
    include_history = case_input["investigation_scope"]["include_customer_history"]
    customer_unique_id = repo.get_customer_unique_id(customer_id)
    related = (
        repo.get_related_order_ids(customer_unique_id, order["order_id"])
        if include_history
        else []
    )
    result = analyze_customer(customer_unique_id, related, include_history)
    trace.log(
        case_id=case_input["case_id"],
        agent="customer",
        action="analyze",
        input_data={"customer_id": customer_id, "include_history": include_history},
        output_data=dict(result),
    )
    return result
