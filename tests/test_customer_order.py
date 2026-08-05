"""Customer and Order/Product agents (seat M2)."""

from __future__ import annotations

from src.agents.customer import CustomerAgent
from src.agents.order_product import OrderProductAgent
from tests.factory import make_bundle, make_item

CUSTOMER = CustomerAgent()
ORDER = OrderProductAgent()


# -- customer ---------------------------------------------------------------


def test_single_order_customer_is_not_repeat():
    facts = CUSTOMER.compute(make_bundle(sibling_order_ids=[]))
    assert facts.customer_unique_id == "u1"
    assert facts.related_order_ids == []
    assert facts.is_repeat_customer is False


def test_repeat_customer_truncates_to_five_but_keeps_the_flag():
    bundle = make_bundle(sibling_order_ids=[f"sib{i}" for i in range(1, 9)])
    facts = CUSTOMER.compute(bundle)
    assert len(facts.related_order_ids) == 5
    assert facts.related_order_ids[0] == "sib1"
    assert facts.is_repeat_customer is True


def test_history_scope_switch_keeps_identity():
    bundle = make_bundle(sibling_order_ids=["sib1"])
    facts = CustomerAgent(include_history=False).compute(bundle)
    assert facts.related_order_ids == []
    assert facts.customer_unique_id == "u1"


def test_customer_agent_emits_no_evidence():
    """Sibling orders are context; they must never become case evidence."""
    bundle = make_bundle(sibling_order_ids=["sib1", "sib2"])
    _, handoff = CUSTOMER.run(bundle, case_id="EC_019")
    assert handoff.evidence_ids == []
    assert handoff.ticket_id == "EC_019"


# -- order / product --------------------------------------------------------


def test_unique_lists_preserve_first_appearance():
    bundle = make_bundle(
        items=[
            make_item(order_item_id=1, seller_id="sB", product_id="pB"),
            make_item(order_item_id=2, seller_id="sA", product_id="pA"),
            make_item(order_item_id=3, seller_id="sB", product_id="pB"),
        ],
        product_categories={"pB": "beleza", "pA": "auto"},
    )
    facts = ORDER.compute(bundle)
    assert facts.seller_ids == ["sB", "sA"]
    assert facts.product_ids == ["pB", "pA"]
    assert facts.category_names == ["beleza", "auto"]


def test_counts_are_true_values_not_truncated_lengths():
    bundle = make_bundle(
        items=[make_item(order_item_id=i, seller_id=f"s{i}", product_id=f"p{i}") for i in range(1, 8)],
        product_categories={f"p{i}": f"cat{i}" for i in range(1, 8)},
    )
    facts = ORDER.compute(bundle)
    assert len(facts.item_ids) == 5
    assert len(facts.seller_ids) == 3
    assert len(facts.product_ids) == 5
    assert len(facts.category_names) == 5
    # Policy reads the counts, so they must survive truncation.
    assert facts.item_count == 7
    assert facts.seller_count == 7
    assert facts.category_count == 7


def test_missing_category_is_dropped_not_nulled():
    bundle = make_bundle(
        items=[make_item(order_item_id=1, product_id="pA"), make_item(order_item_id=2, product_id="pB")],
        product_categories={"pA": "auto", "pB": None},
    )
    facts = ORDER.compute(bundle)
    assert facts.category_names == ["auto"]
    assert facts.category_count == 1


def test_no_item_row_gives_empty_arrays_and_zero_totals():
    facts = ORDER.compute(make_bundle(items=[], product_categories={}))
    assert facts.item_ids == []
    assert facts.seller_ids == []
    assert facts.product_ids == []
    assert facts.category_names == []
    assert facts.item_count == 0
    # Sums over an empty list are 0.0; only expected/difference/reconciled
    # are unknown, and those live in PaymentReconciliation.
    assert facts.item_total_brl == 0.0
    assert facts.freight_total_brl == 0.0


def test_product_scope_switch():
    facts = OrderProductAgent(include_product_context=False).compute(make_bundle())
    assert facts.product_ids == []
    assert facts.category_names == []
    # Item and seller identity are affected entities, not product context.
    assert facts.item_ids == ["o1:1"]


def test_order_evidence_covers_order_and_items():
    bundle = make_bundle(items=[make_item(order_item_id=i) for i in range(1, 8)])
    _, handoff = ORDER.run(bundle, case_id="EC_001")
    assert handoff.evidence_ids[0] == "order:o1"
    assert handoff.evidence_ids[1:] == [f"item:o1:{i}" for i in range(1, 6)]
