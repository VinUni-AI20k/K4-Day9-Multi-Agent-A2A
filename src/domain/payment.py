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
    payment_total_brl = round(sum(float(payment["payment_value"]) for payment in payments), 2)

    payment_types: list[str] = []
    for payment in payments:
        payment_type = payment["payment_type"]
        if payment_type not in payment_types:
            payment_types.append(payment_type)

    if not items:
        return {
            "currency": CURRENCY,
            "item_total_brl": None,
            "freight_total_brl": None,
            "expected_total_brl": None,
            "payment_total_brl": payment_total_brl,
            "difference_brl": None,
            "reconciled": None,
            "payment_types": payment_types,
        }

    item_total_brl = round(sum(float(item["price"]) for item in items), 2)
    freight_total_brl = round(sum(float(item["freight_value"]) for item in items), 2)
    expected_total_brl = round(item_total_brl + freight_total_brl, 2)
    difference_brl = round(payment_total_brl - expected_total_brl, 2)

    return {
        "currency": CURRENCY,
        "item_total_brl": item_total_brl,
        "freight_total_brl": freight_total_brl,
        "expected_total_brl": expected_total_brl,
        "payment_total_brl": payment_total_brl,
        "difference_brl": difference_brl,
        "reconciled": abs(difference_brl) <= RECONCILE_TOLERANCE_BRL,
        "payment_types": payment_types,
    }
