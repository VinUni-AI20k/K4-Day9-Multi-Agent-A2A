"""
agents/order_product_agent.py
------------------------------
Order & Product Agent: extracts item, seller, product and category info.

Input : raw case data dict from DataFetcher
Output: { item_ids, seller_ids, product_ids, categories }

NO LLM.
"""

from __future__ import annotations


class OrderProductAgent:
    def run(self, raw: dict) -> dict:
        order_id    = raw["order"]["order_id"]
        items       = raw.get("items", [])
        product_ids = raw.get("product_ids", [])
        categories  = raw.get("categories", [])
        seller_ids  = raw.get("seller_ids", [])

        # item_ids in format <order_id>:<order_item_id>
        item_ids = [
            f"{order_id}:{item.get('order_item_id', '')}"
            for item in items
        ]

        return {
            "item_ids":    item_ids[:5],
            "seller_ids":  seller_ids[:3],
            "product_ids": product_ids[:5],
            "categories":  categories[:5],
        }
