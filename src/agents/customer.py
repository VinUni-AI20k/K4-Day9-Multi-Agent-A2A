"""Customer identity and purchase history agent (seat M2).

Hard rule enforced here: historical orders belong to
``customer_context.related_order_ids`` only.  They must never leak into
``affected_entities.order_ids`` and never produce an ``order:<sibling>``
evidence ID.
"""

from __future__ import annotations

from src.agents.base import BaseAgent
from src.config import LIMITS
from src.contracts import CustomerContext, OrderBundle


class CustomerAgent(BaseAgent):
    name = "customer_agent"
    default_question = "Xác định danh tính khách hàng và lịch sử đơn hàng liên quan."

    def __init__(self, llm=None, trace=None, include_history: bool = True) -> None:
        super().__init__(llm, trace)
        self.include_history = include_history

    def compute(self, bundle: OrderBundle) -> CustomerContext:
        siblings = list(bundle.sibling_order_ids)
        related = siblings[: LIMITS["related_order_ids"]] if self.include_history else []
        return CustomerContext(
            customer_unique_id=bundle.customer_unique_id,
            related_order_ids=related,
            # Repeat status reflects the data, not the truncated list.
            is_repeat_customer=len(siblings) >= 1,
        )

    def evidence(self, bundle: OrderBundle, facts: CustomerContext) -> list[str]:
        # Deliberately empty: sibling orders are context, not case evidence.
        return []

    def review_payload(self, bundle: OrderBundle) -> dict:
        return {
            "order_id": bundle.order_id,
            "customer_id": bundle.customer_id,
            "customer_unique_id": bundle.customer_unique_id,
            "sibling_order_count": len(bundle.sibling_order_ids),
        }

    def suggestion(self, facts: CustomerContext) -> str:
        if facts.is_repeat_customer:
            return f"Khách đã có {len(facts.related_order_ids)} order khác; thêm secondary issue repeat_customer."
        return "Khách chỉ có một order; không thêm repeat_customer."

    def clarify(self, bundle: OrderBundle, facts: CustomerContext, question: str) -> str:
        return (
            f"Xác nhận customer_unique_id={facts.customer_unique_id} với "
            f"{len(bundle.sibling_order_ids)} order lịch sử, không đưa vào affected_entities."
        )
