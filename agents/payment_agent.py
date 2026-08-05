"""
agents/payment_agent.py
-----------------------
Payment Agent: reconciles payment rows against expected order total.

Input : raw case data dict from DataFetcher
Output: payment_reconciliation dict (matches output schema)

NO LLM — uses core/calculator.py.
"""

from __future__ import annotations
from core.calculator import calculate_payment


class PaymentAgent:
    def run(self, raw: dict) -> dict:
        items    = raw.get("items", [])
        payments = raw.get("payments", [])
        return calculate_payment(items, payments)
