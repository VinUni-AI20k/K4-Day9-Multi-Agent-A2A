from __future__ import annotations

import pytest

from src.agents.payment_agent import PaymentAgent
from tests._support import get_repo


class PaymentRepoStub:
    def __init__(self, rows: list[dict[str, str]]) -> None:
        self.rows = rows

    def payments(self, order_id: str) -> list[dict[str, str]]:
        return list(self.rows)


def item(price: str = "10.00", freight: str = "0.00") -> dict[str, str]:
    return {"price": price, "freight_value": freight}


def payment(value: str, sequence: str = "1", installments: str = "99") -> dict[str, str]:
    return {
        "payment_value": value,
        "payment_sequential": sequence,
        "payment_type": "credit_card",
        "payment_installments": installments,
    }


@pytest.mark.parametrize(
    ("difference", "expected"), [("10.10", True), ("10.11", False)]
)
def test_reconciliation_tolerance_boundary(difference: str, expected: bool) -> None:
    payload = PaymentAgent().investigate(
        "EC_999", "order", [item()], PaymentRepoStub([payment(difference)])
    ).payload
    assert payload["analysis"]["reconciled"] is expected


def test_split_payment_sorted_by_sequence_and_not_multiplied_by_installments() -> None:
    rows = [payment("4.00", "2", "20"), payment("6.00", "1", "30")]
    payload = PaymentAgent().investigate(
        "EC_999", "order", [item()], PaymentRepoStub(rows)
    ).payload
    assert [row["payment_sequential"] for row in payload["payments"]] == ["1", "2"]
    assert payload["analysis"]["payment_total_brl"] == 10.0
    assert payload["split_payment"] is True


def test_no_item_order_uses_null_reconciliation() -> None:
    repo = get_repo()
    order_id = "73628c6d02ed8f6134d9752cd7b83c2a"
    analysis = PaymentAgent().investigate("EC_012", order_id, [], repo).payload[
        "analysis"
    ]
    assert analysis["item_total_brl"] == 0.0
    assert analysis["expected_total_brl"] is None
    assert analysis["difference_brl"] is None
    assert analysis["reconciled"] is None


def test_money_is_rounded_half_up_to_two_decimals() -> None:
    payload = PaymentAgent().investigate(
        "EC_999", "order", [item("10.005")], PaymentRepoStub([payment("10.005")])
    ).payload
    assert payload["analysis"]["item_total_brl"] == 10.01
    assert payload["analysis"]["payment_total_brl"] == 10.01
