from __future__ import annotations

from datetime import datetime

import pytest

from src.config import CSV_FILES
from src.schemas import InvestigationError
from tests._support import ROOT, get_repo


def test_data_directory_uses_all_nine_normalized_names() -> None:
    assert set(CSV_FILES.values()) == {
        path.name for path in (ROOT / "data").glob("*.csv")
    }


def test_repository_joins_and_preserves_string_ids() -> None:
    repo = get_repo()
    order_id = "9b75cdaf2d85857ef023980e15d01546"
    order = repo.get_order(order_id)
    customer = repo.get_customer(order["customer_id"])
    assert isinstance(order["order_id"], str)
    assert customer["customer_unique_id"]
    assert len(repo.get_order_items(order_id)) == 2
    assert len(repo.get_order_payments(order_id)) == 1


def test_repository_exposes_version_independent_normalized_datetime() -> None:
    value = get_repo().order_datetime(
        "9b75cdaf2d85857ef023980e15d01546",
        "order_delivered_customer_date",
    )
    assert value == datetime(2018, 6, 19, 1, 28, 42)


def test_unknown_order_raises_clear_error() -> None:
    with pytest.raises(InvestigationError, match="Unknown claimed_order_id"):
        get_repo().get_order("not-an-order")
