from __future__ import annotations

from src.agents.customer_agent import CustomerAgent
from tests._support import get_repo


def test_customer_agent_finds_repeat_history_and_excludes_current_order() -> None:
    repo = get_repo()
    order_id = "eb09635680fadffb33358e40b05c9029"
    payload = CustomerAgent().investigate(
        "EC_002", repo.get_order(order_id), repo, True
    ).payload
    assert payload["repeat_customer"] is True
    assert order_id not in payload["related_order_ids"]
    assert len(payload["related_order_ids"]) <= 5


def test_customer_agent_respects_disabled_history_scope() -> None:
    repo = get_repo()
    order_id = "eb09635680fadffb33358e40b05c9029"
    payload = CustomerAgent().investigate(
        "EC_002", repo.get_order(order_id), repo, False
    ).payload
    assert payload["related_order_ids"] == []
    assert payload["repeat_customer"] is False

