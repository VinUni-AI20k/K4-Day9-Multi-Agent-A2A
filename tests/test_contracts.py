"""Smoke tests for shared contracts — run after any PR touching types/constants."""

from src.constants import PRIMARY_ISSUES, SECONDARY_ISSUE_ORDER
from src.types import CaseInput, DeliveryResult, PaymentResult, PolicyResult


def test_primary_issues_count():
    assert len(PRIMARY_ISSUES) == 6


def test_secondary_issues_order():
    assert SECONDARY_ISSUE_ORDER == (
        "multi_item_order",
        "multi_seller_order",
        "split_payment",
        "repeat_customer",
        "multiple_categories",
    )


def test_typed_dict_imports():
    # Ensures types module is importable and stable
    assert "case_id" in CaseInput.__annotations__
    assert "delivery_variance_hours" in DeliveryResult.__annotations__
    assert "reconciled" in PaymentResult.__annotations__
    assert "evidence_ids" in PolicyResult.__annotations__
