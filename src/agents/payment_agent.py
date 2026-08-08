"""Payment agent — OWNED BY PERSON B."""

from __future__ import annotations

from src.agents.base import TraceLogger
from src.domain.payment import reconcile_payment
from src.types import CaseInput, ItemRow, PaymentResult, PaymentRow


def run_payment_agent(
    case_input: CaseInput,
    items: list[ItemRow],
    payments: list[PaymentRow],
    trace: TraceLogger,
) -> PaymentResult:
    result = reconcile_payment(items, payments)
    trace.log(
        case_id=case_input["case_id"],
        agent="payment",
        action="reconcile",
        input_data={"item_count": len(items), "payment_count": len(payments)},
        output_data=dict(result),
    )
    return result
