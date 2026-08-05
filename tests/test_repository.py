from __future__ import annotations

import json
from pathlib import Path

import pytest

from dispute_resolution.data import OlistDataRepository
from dispute_resolution.schemas.case import CaseInput


@pytest.fixture(scope="session")
def repository() -> OlistDataRepository:
    return OlistDataRepository(Path("data"))


def test_dataset_is_indexed_with_expected_source_counts(repository):
    assert repository.summary().orders == 99_441
    assert repository.summary().customers == 99_441
    assert repository.summary().order_items == 112_650
    assert repository.summary().payments == 103_886
    assert repository.summary().products == 32_951
    assert repository.summary().sellers == 3_095


def test_order_payment_and_delivery_facts_are_deterministic(repository):
    order_id = "00010242fe8c5a6d1ba2dd792cb16214"

    order = repository.get_order_context(order_id)
    payment = repository.get_payment_context(order_id)
    delivery = repository.get_delivery_context(order_id)

    assert order.item_ids == [f"{order_id}:1"]
    assert order.item_facts[0].category_name == "cool_stuff"
    assert payment.reconciliation.expected_total_brl == 72.19
    assert payment.reconciliation.payment_total_brl == 72.19
    assert payment.reconciliation.reconciled is True
    assert delivery.analysis.delivery_variance_hours == -192.27
    assert delivery.analysis.late_handoff_seller_ids == [
        "48436dade18ac8b2bce089ec2a041202"
    ]


def test_customer_history_and_all_official_inputs_resolve(repository):
    related = repository.get_customer_context("e481f51cbdc54678b7cc49136f2d6af7")
    assert related.related_order_ids == ["69923a4e07ce446644394df37a710286"]

    inputs = sorted(Path("input").glob("EC_*.json"))
    assert len(inputs) == 50
    for path in inputs:
        case = CaseInput.model_validate(json.loads(path.read_text(encoding="utf-8")))
        repository.assert_order_exists(case.customer_request.claimed_order_id)
