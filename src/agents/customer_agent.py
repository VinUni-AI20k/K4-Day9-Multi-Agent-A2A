"""Customer identity and order-history specialist."""

from __future__ import annotations

from ..data_repository import OlistRepository
from ..schemas import AgentMessage, CustomerAgentResult


class CustomerAgent:
    name = "customer_agent"

    def investigate(
        self, case_id: str, order: dict[str, str], repo: OlistRepository, include_history: bool
    ) -> AgentMessage:
        customer = repo.customer(order["customer_id"])
        related = []
        if include_history:
            related = [
                order_id
                for order_id in repo.customer_order_ids(customer["customer_unique_id"])
                if order_id != order["order_id"]
            ][:5]
        result = CustomerAgentResult(
            customer_unique_id=customer["customer_unique_id"],
            related_order_ids=related,
            repeat_customer=bool(related),
        )
        return AgentMessage(
            case_id=case_id,
            sender=self.name,
            recipient="coordinator_agent",
            kind="customer_context",
            payload=result.model_dump(mode="python"),
        )
