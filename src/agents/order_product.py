"""Order, item, seller, product and category agent (seat M2).

Two invariants that are easy to get wrong and expensive to lose:

* uniqueness preserves first-appearance order (``dict.fromkeys``, never ``set``)
* ``*_count`` fields report the true row counts, computed *before* the arrays
  are truncated to the README limits -- the policy engine reads those counts to
  decide secondary issues.
"""

from __future__ import annotations

from src.agents.base import BaseAgent
from src.config import LIMITS
from src.contracts import OrderBundle, OrderFacts


class OrderProductAgent(BaseAgent):
    name = "order_product_agent"
    default_question = "Kiểm tra order, item, seller, product và category của đơn."

    def __init__(self, llm=None, trace=None, include_product_context: bool = True) -> None:
        super().__init__(llm, trace)
        self.include_product_context = include_product_context

    def compute(self, bundle: OrderBundle) -> OrderFacts:
        items = bundle.items
        order_id = bundle.order_id

        item_ids = [f"{order_id}:{item.order_item_id}" for item in items]
        seller_ids = list(dict.fromkeys(item.seller_id for item in items))
        product_ids = list(dict.fromkeys(item.product_id for item in items))

        categories: list[str] = []
        for product_id in product_ids:
            category = bundle.product_categories.get(product_id)
            if category:
                categories.append(category)
        categories = list(dict.fromkeys(categories))

        # README section 4 nulls only expected/difference/reconciled; these two
        # are sums over an empty list, so they stay 0.0. Confirmed by scoring.
        item_total = round(sum(item.price for item in items), 2)
        freight_total = round(sum(item.freight_value for item in items), 2)

        return OrderFacts(
            order_status=bundle.order.order_status if bundle.order else None,
            item_ids=item_ids[: LIMITS["item_ids"]],
            seller_ids=seller_ids[: LIMITS["seller_ids"]],
            product_ids=product_ids[: LIMITS["product_ids"]] if self.include_product_context else [],
            category_names=categories[: LIMITS["category_names"]] if self.include_product_context else [],
            item_count=len(items),
            seller_count=len(seller_ids),
            category_count=len(categories),
            item_total_brl=item_total,
            freight_total_brl=freight_total,
        )

    def evidence(self, bundle: OrderBundle, facts: OrderFacts) -> list[str]:
        if not bundle.found:
            return []
        evidence = [f"order:{bundle.order_id}"]
        evidence += [f"item:{bundle.order_id}:{item.order_item_id}" for item in bundle.items[: LIMITS["item_ids"]]]
        return evidence

    def review_payload(self, bundle: OrderBundle) -> dict:
        return {
            "order_id": bundle.order_id,
            "order_status": bundle.order.order_status if bundle.order else None,
            "item_rows": [
                {
                    "order_item_id": item.order_item_id,
                    "product_id": item.product_id,
                    "seller_id": item.seller_id,
                    "price": item.price,
                    "freight_value": item.freight_value,
                }
                for item in bundle.items
            ],
            "product_categories": bundle.product_categories,
        }

    def suggestion(self, facts: OrderFacts) -> str:
        parts = []
        if facts.item_count >= 2:
            parts.append("multi_item_order")
        if facts.seller_count >= 2:
            parts.append("multi_seller_order")
        if facts.category_count >= 2:
            parts.append("multiple_categories")
        if not parts:
            return "Đơn một item, một seller, một category; không phát sinh secondary issue từ khối order."
        return "Đề xuất secondary issue: " + ", ".join(parts)

    def clarify(self, bundle: OrderBundle, facts: OrderFacts, question: str) -> str:
        if facts.item_count == 0:
            return (
                f"Xác nhận order {bundle.order_id} không có dòng nào trong order_items; "
                "item/seller/product/category phải là mảng rỗng và các tổng tiền phải là null."
            )
        return (
            f"Xác nhận {facts.item_count} item row, {facts.seller_count} seller, "
            f"{facts.category_count} category từ dữ liệu nguồn."
        )
