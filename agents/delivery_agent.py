"""
agents/delivery_agent.py
------------------------
Delivery Agent: analyses delivery and seller handoff timings.

Input : raw case data dict from DataFetcher
Output: delivery_analysis dict (matches output schema)

NO LLM — uses core/calculator.py.
"""

from __future__ import annotations
from core.calculator import calculate_delivery


class DeliveryAgent:
    def run(self, raw: dict) -> dict:
        order = raw.get("order", {})
        items = raw.get("items", [])
        return calculate_delivery(order, items)
