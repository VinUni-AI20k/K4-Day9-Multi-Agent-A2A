"""Policy agent — OWNED BY PERSON C."""

from __future__ import annotations

from src.agents.base import TraceLogger
from src.policy.engine import apply_policy_v2
from src.types import (
    CustomerResult,
    DeliveryResult,
    ItemRow,
    OrderProductResult,
    OrderRow,
    PaymentResult,
    PaymentRow,
    PolicyResult,
)


def run_policy_agent(
    case_input: CaseInput,
    order: OrderRow,
    items: list[ItemRow],
    payments: list[PaymentRow],
    delivery: DeliveryResult,
    payment_recon: PaymentResult,
    customer: CustomerResult,
    order_product: OrderProductResult,
    trace: TraceLogger,
) -> PolicyResult:
    result = apply_policy_v2(
        order, items, payments, delivery, payment_recon, customer, order_product
    )
    trace.log(
        case_id=case_input["case_id"],
        agent="policy",
        action="apply_policy_v2",
        input_data={"policy_version": case_input["policy_version"]},
        output_data=dict(result),
    )
    return result
