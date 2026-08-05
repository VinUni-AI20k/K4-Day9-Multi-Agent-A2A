"""Datastore joins plus a full end-to-end pass over the real input set.

These are the only tests that touch data/; everything else runs on fixtures.
"""

from __future__ import annotations

import json

import pytest

from src.config import INPUT_DIR
from src.datastore import get_store
from src.graph import Coordinator
from src.llm import LLMClient
from src.trace import NullTrace

pytestmark = pytest.mark.skipif(not (INPUT_DIR / "EC_001.json").exists(), reason="input/ not published yet")


@pytest.fixture(scope="module")
def store():
    return get_store()


@pytest.fixture(scope="module")
def coordinator(store):
    # Unit/E2E assertions here exercise the deterministic fixed-graph path.
    # Never let a developer's .env silently turn the test suite into a remote
    # integration run.
    return Coordinator(store=store, llm=LLMClient(enabled=False), trace=NullTrace())


def load(case_id: str) -> dict:
    return json.loads((INPUT_DIR / f"{case_id}.json").read_text(encoding="utf-8"))


# -- datastore --------------------------------------------------------------


def test_tables_are_fully_indexed(store):
    assert len(store.orders) == 99441
    assert len(store.customer_unique) == 99441
    assert len(store.category_en) == 71  # utf-8-sig stripped the BOM


def test_bundle_joins_every_side(store):
    bundle = store.get_bundle(load("EC_002")["customer_request"]["claimed_order_id"])
    assert bundle.found is True
    assert bundle.customer_unique_id is not None
    assert bundle.items and bundle.payments
    assert all(item.product_id in bundle.product_categories for item in bundle.items)


def test_rows_come_back_in_stable_order(store):
    bundle = store.get_bundle(load("EC_009")["customer_request"]["claimed_order_id"])
    assert [i.order_item_id for i in bundle.items] == sorted(i.order_item_id for i in bundle.items)
    assert [p.payment_sequential for p in bundle.payments] == sorted(p.payment_sequential for p in bundle.payments)


def test_current_order_is_excluded_from_its_own_siblings(store):
    order_id = load("EC_019")["customer_request"]["claimed_order_id"]
    bundle = store.get_bundle(order_id)
    assert order_id not in bundle.sibling_order_ids


def test_timestamps_keep_the_csv_formatting(store):
    bundle = store.get_bundle(load("EC_002")["customer_request"]["claimed_order_id"])
    assert bundle.order.order_delivered_customer_date == "2018-03-31 15:23:33"


def test_unknown_order_returns_an_empty_bundle(store):
    bundle = store.get_bundle("does-not-exist")
    assert bundle.found is False
    assert bundle.items == [] and bundle.payments == []


def test_missing_order_produces_a_safe_skeleton(coordinator):
    case = load("EC_001")
    case = {**case, "case_id": "EC_999",
            "customer_request": {**case["customer_request"], "claimed_order_id": "does-not-exist"}}
    payload, errors = coordinator.run_case(case)
    assert errors == []
    assert payload["affected_entities"]["order_ids"] == []
    assert payload["evidence_ids"] == []
    assert payload["case_assessment"]["confidence"] == 0.1


# -- end to end -------------------------------------------------------------


def test_readme_worked_example_reproduces_exactly(coordinator):
    payload, errors = coordinator.run_case(load("EC_002"))
    assert errors == []
    delivery = payload["delivery_analysis"]
    recon = payload["payment_reconciliation"]
    assert delivery["delivery_variance_hours"] == 87.39
    assert delivery["seller_handoff_analysis"][0]["handoff_variance_hours"] == 1.04
    assert recon["item_total_brl"] == 194.0
    assert recon["freight_total_brl"] == 18.27
    assert recon["expected_total_brl"] == 212.27
    assert recon["payment_total_brl"] == 212.27
    assert recon["payment_types"] == ["credit_card", "voucher"]
    assert payload["financial_resolution"]["recommended_refund_brl"] == 18.27
    assert payload["case_assessment"]["primary_issue"] == "late_delivery_seller"


@pytest.mark.parametrize("case_id", ["EC_012", "EC_031", "EC_033", "EC_034", "EC_035", "EC_043"])
def test_unavailable_orders_use_the_null_matrix(coordinator, case_id):
    payload, errors = coordinator.run_case(load(case_id))
    assert errors == []
    recon = payload["payment_reconciliation"]
    for field in ("expected_total_brl", "difference_brl", "reconciled"):
        assert recon[field] is None, field
    # Sums over an empty item list are 0.0, not unknown.
    assert recon["item_total_brl"] == 0.0
    assert recon["freight_total_brl"] == 0.0
    assert payload["affected_entities"]["item_ids"] == []
    assert payload["affected_entities"]["seller_ids"] == []
    assert payload["product_context"]["product_ids"] == []
    assert payload["product_context"]["category_names"] == []
    assert payload["delivery_analysis"]["seller_handoff_analysis"] == []
    assert payload["case_assessment"]["primary_issue"] == "unavailable_order_paid"
    assert payload["resolution_actions"] == ["issue_full_refund", "verify_refund_completion"]


def test_every_case_passes_all_gates(coordinator):
    """The full 50-case sweep, with the expected hand-curated distribution."""
    from collections import Counter

    distribution: Counter[str] = Counter()
    failures = []
    for path in sorted(INPUT_DIR.glob("EC_*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        payload, errors = coordinator.run_case(case)
        distribution[payload["case_assessment"]["primary_issue"]] += 1
        if errors:
            failures.append((case["case_id"], errors[:2]))

    assert failures == []
    assert dict(distribution) == {
        "late_delivery_seller": 10,
        "late_delivery_logistics": 10,
        "unsupported_late_claim": 8,
        "canceled_order_paid": 8,
        "valid_split_payment": 8,
        "unavailable_order_paid": 6,
    }


def test_history_never_leaks_into_affected_entities(coordinator):
    for path in sorted(INPUT_DIR.glob("EC_*.json")):
        payload, _ = coordinator.run_case(json.loads(path.read_text(encoding="utf-8")))
        siblings = set(payload["customer_context"]["related_order_ids"])
        assert not siblings & set(payload["affected_entities"]["order_ids"])
        assert not any(e.startswith("order:") and e.split(":", 1)[1] in siblings for e in payload["evidence_ids"])
