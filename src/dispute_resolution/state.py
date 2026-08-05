"""Serializable state shared by LangGraph nodes."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from dispute_resolution.schemas.case import CaseInput, CaseOutput
from dispute_resolution.schemas.handoffs import (
    CustomerHandoff,
    DeliveryHandoff,
    OrderHandoff,
    PaymentHandoff,
    PolicyHandoff,
    RouterHandoff,
    VerificationHandoff,
)


class InvestigationState(TypedDict, total=False):
    run_id: str
    case: CaseInput
    customer_handoff: CustomerHandoff
    order_handoff: OrderHandoff
    payment_handoff: PaymentHandoff
    delivery_handoff: DeliveryHandoff
    policy_handoff: PolicyHandoff
    draft_output: CaseOutput
    verification_handoff: VerificationHandoff
    routing_handoff: RouterHandoff
    route_history: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]
