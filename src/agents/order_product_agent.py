"""Order, item, seller, and product-context specialist."""

from __future__ import annotations

from ..data_repository import OlistRepository
from ..schemas import AgentMessage, OrderProductAgentResult, stable_unique


class OrderProductAgent:
    name = "order_product_agent"

    def investigate(
        self, case_id: str, order: dict[str, str], repo: OlistRepository, include_products: bool
    ) -> AgentMessage:
        items = repo.items(order["order_id"])
        seller_ids = stable_unique([item["seller_id"] for item in items])
        product_ids = stable_unique([item["product_id"] for item in items])
        all_categories = stable_unique(
            [
                (repo.product(product_id) or {}).get("product_category_name", "")
                for product_id in product_ids
            ]
        )
        visible_product_ids = product_ids if include_products else []
        visible_categories = all_categories if include_products else []
        result = OrderProductAgentResult(
            order=order,
            items=items,
            item_ids=[
                f"{order['order_id']}:{item['order_item_id']}" for item in items[:5]
            ],
            seller_ids=seller_ids,
            product_ids=visible_product_ids,
            category_names=visible_categories,
            multi_item_order=len(items) >= 2,
            multi_seller_order=len(seller_ids) >= 2,
            multiple_categories=len(all_categories) >= 2,
        )

        return AgentMessage(
            case_id=case_id,
            sender=self.name,
            recipient="coordinator_agent",
            kind="order_product_facts",
            payload=result.model_dump(mode="python"),
        )
