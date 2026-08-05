from __future__ import annotations

from src.agents.order_product_agent import OrderProductAgent
from tests._support import get_repo


def test_order_product_agent_detects_multi_seller_and_category_flags() -> None:
    repo = get_repo()
    order_id = "cf788ee4258fde5130bb5651bda63918"
    payload = OrderProductAgent().investigate(
        "EC_007", repo.get_order(order_id), repo, True
    ).payload
    assert payload["multi_item_order"] is True
    assert payload["multi_seller_order"] is True
    assert payload["multiple_categories"] is True
    assert len(payload["item_ids"]) == 2


def test_order_without_items_returns_empty_context() -> None:
    repo = get_repo()
    order_id = "73628c6d02ed8f6134d9752cd7b83c2a"
    payload = OrderProductAgent().investigate(
        "EC_012", repo.get_order(order_id), repo, True
    ).payload
    assert payload["items"] == []
    assert payload["item_ids"] == []
    assert payload["seller_ids"] == []
    assert payload["product_ids"] == []
    assert payload["category_names"] == []
