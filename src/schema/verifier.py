"""
Output verifier — OWNED BY PERSON C.

Returns list of error strings. Empty list = pass (safe to write output).
"""

from __future__ import annotations

from src.constants import (
    MAX_CATEGORY_NAMES,
    MAX_EVIDENCE_IDS,
    MAX_ITEM_IDS,
    MAX_ORDER_IDS,
    MAX_PAYMENT_IDS,
    MAX_PRODUCT_IDS,
    MAX_RELATED_ORDER_IDS,
    MAX_RESOLUTION_ACTIONS,
    MAX_RESPONSIBLE_PARTIES,
    MAX_ROOT_CAUSES,
    MAX_SELLER_IDS,
    PRIMARY_ISSUES,
    SECONDARY_ISSUE_ORDER,
)
from src.types import CaseOutput


def verify_output(output: CaseOutput) -> list[str]:
    """
    Person C: validate schema, limits, evidence format, enum values.

    Hard gate failures here = 0 points for the case on leaderboard.
    """
    raise NotImplementedError("Person C: implement verify_output")
