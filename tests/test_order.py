"""Unit tests for OrderProductAgent (M2 — B3, B4, B5)."""

import json
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.contracts import (
    OrderBundle, OrderFacts,
    CaseInput, CustomerRequest, InvestigationScope,
)
from src.agents.order_product import run_order_product_agent

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "bundles"


def _load_bundle(name: str) -> OrderBundle:
    with open(FIXTURES / name, encoding="utf-8") as f:
        return OrderBundle.model_validate(json.load(f))


def _make_state(bundle: OrderBundle):
    return {
        "case_id": "EC_001",
        "input_payload": CaseInput(
            case_id="EC_001",
            customer_request=CustomerRequest(
                language="vi",
                message="Test",
                claimed_order_id=bundle.order_id,
            ),
            investigation_scope=InvestigationScope(
                include_customer_history=True,
                include_product_context=True,
            ),
            policy_version="EC_POLICY_V2",
        ),
        "bundle": bundle,
    }


# ────────────────────────────────────────────────
# B3: Basic OrderProductAgent
# ────────────────────────────────────────────────

class TestOrderProductBasic:

    def test_single_item_order(self):
        bundle = _load_bundle("delivered_on_time.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert isinstance(facts, OrderFacts)
        assert facts.order_status == "delivered"
        assert facts.item_count == 1
        assert facts.seller_count == 1
        assert len(facts.item_ids) == 1
        assert len(facts.seller_ids) == 1
        assert facts.item_total_brl == 29.99
        assert facts.freight_total_brl == 8.72

    def test_multi_seller_order(self):
        bundle = _load_bundle("multi_seller.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.item_count == 3
        assert facts.seller_count == 3
        assert len(facts.seller_ids) == 3  # exactly 3 unique sellers
        assert len(facts.item_ids) == 3

    def test_category_names_deduped(self):
        """Multi-seller has 2 unique categories (informatica_acessorios appears twice)."""
        bundle = _load_bundle("multi_seller.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.category_count == 2  # informatica_acessorios + telefonia
        assert len(facts.category_names) == 2
        # Order must be preserved (informatica first, telefonia second)
        assert facts.category_names[0] == "informatica_acessorios"
        assert facts.category_names[1] == "telefonia"


# ────────────────────────────────────────────────
# B4: *_count is REAL count BEFORE truncation
# ────────────────────────────────────────────────

class TestRealCounts:

    def test_item_count_exceeds_truncation(self):
        """7 items → item_count=7, but item_ids capped at 5."""
        bundle = _load_bundle("many_items.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.item_count == 7  # REAL count
        assert len(facts.item_ids) == 5  # truncated

    def test_seller_count_exceeds_truncation(self):
        """6 unique sellers → seller_count=6, but seller_ids capped at 3."""
        bundle = _load_bundle("many_items.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.seller_count == 6  # REAL count
        assert len(facts.seller_ids) == 3  # truncated

    def test_category_count_exceeds_truncation(self):
        """7 unique categories → category_count=7, but category_names capped at 5."""
        bundle = _load_bundle("many_items.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.category_count == 7  # REAL count
        assert len(facts.category_names) == 5  # truncated


# ────────────────────────────────────────────────
# B5: Unique preserves order + no null categories
# ────────────────────────────────────────────────

class TestUniquePreservesOrder:

    def test_seller_order_preserved(self):
        """Sellers appear in order of first occurrence in items."""
        bundle = _load_bundle("multi_seller.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        expected = ["seller_alpha_001", "seller_beta_002", "seller_gamma_003"]
        assert facts.seller_ids == expected

    def test_no_null_in_categories(self):
        """Null/empty categories must be excluded."""
        bundle = _load_bundle("delivered_on_time.json")
        # Inject a None category
        bundle.product_categories["extra_product"] = None
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert None not in facts.category_names
        assert "" not in facts.category_names


# ────────────────────────────────────────────────
# Edge cases
# ────────────────────────────────────────────────

class TestOrderProductEdgeCases:

    def test_no_items(self):
        """Order with no items → all lists empty, totals None."""
        bundle = _load_bundle("no_items.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.item_ids == []
        assert facts.seller_ids == []
        assert facts.product_ids == []
        assert facts.category_names == []
        assert facts.item_count == 0
        assert facts.seller_count == 0
        assert facts.category_count == 0
        assert facts.item_total_brl is None
        assert facts.freight_total_brl is None

    def test_order_not_found(self):
        """bundle.found=False → empty OrderFacts."""
        bundle = _load_bundle("order_not_found.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.order_status is None
        assert facts.item_count == 0
        assert facts.item_total_brl is None

    def test_evidence_ids_format(self):
        """Evidence must be order:<oid> + item:<oid>:<n> format."""
        bundle = _load_bundle("multi_seller.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        handoff = result["handoffs"][0]
        # First evidence is always order:<order_id>
        assert handoff.evidence_ids[0] == f"order:{bundle.order_id}"
        # Item evidence follows
        for eid in handoff.evidence_ids[1:]:
            assert eid.startswith("item:"), f"Expected item evidence, got: {eid}"

    def test_totals_rounded(self):
        """Totals must be rounded to 2 decimal places."""
        bundle = _load_bundle("multi_seller.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        facts = result["order_facts"]
        assert facts.item_total_brl == round(50.00 + 75.00 + 120.00, 2)
        assert facts.freight_total_brl == round(10.00 + 12.50 + 18.00, 2)

    def test_handoff_structure(self):
        """Handoff has correct agent names."""
        bundle = _load_bundle("delivered_on_time.json")
        state = _make_state(bundle)
        result = run_order_product_agent(state)

        handoff = result["handoffs"][0]
        assert handoff.from_agent == "order_product_agent"
        assert handoff.to_agent == "policy_agent"
