"""
Payment domain — OWNED BY PERSON B.

Pure function: no CSV I/O, no file writes, no LLM calls.
"""

from __future__ import annotations

from src.constants import CURRENCY, RECONCILE_TOLERANCE_BRL
from src.types import ItemRow, PaymentResult, PaymentRow


def reconcile_payment(items: list[ItemRow], payments: list[PaymentRow]) -> PaymentResult:
    """
    Person B: implement payment reconciliation.

    Formulas (README):
      item_total_brl   = sum(price)
      freight_total_brl = sum(freight_value)
      expected_total_brl = item_total + freight_total
      payment_total_brl = sum(payment_value)
      difference_brl = payment_total - expected_total
      reconciled = abs(difference) <= 0.10

    Edge case — no items:
      item_total_brl, freight_total_brl, expected_total_brl,
      difference_brl, reconciled = None
      payment_total_brl still computed from payments (0 if empty)
    """
    raise NotImplementedError("Person B: implement reconcile_payment")
