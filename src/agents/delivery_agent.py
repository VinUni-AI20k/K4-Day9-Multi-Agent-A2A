"""Delivery agent — OWNED BY PERSON B."""

from __future__ import annotations

from src.agents.base import TraceLogger
from src.domain.delivery import analyze_delivery
from src.types import CaseInput, DeliveryResult, ItemRow, OrderRow


def run_delivery_agent(
    case_input: CaseInput,
    order: OrderRow,
    items: list[ItemRow],
    trace: TraceLogger,
) -> DeliveryResult:
    result = analyze_delivery(order, items)
    trace.log(
        case_id=case_input["case_id"],
        agent="delivery",
        action="analyze",
        input_data={"order_id": order["order_id"]},
        output_data=dict(result),
    )
    return result
