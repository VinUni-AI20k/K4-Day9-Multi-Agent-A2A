"""Unit tests for CustomerAgent (M2 — B1, B2)."""

import json
import sys
from pathlib import Path
import pytest

# Ensure src is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.contracts import (
    OrderBundle, OrderRow, ItemRow, PaymentRow,
    CustomerContext, CaseInput, CustomerRequest, InvestigationScope,
)
from src.agents.customer import run_customer_agent

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "bundles"


def _load_bundle(name: str) -> OrderBundle:
    with open(FIXTURES / name, encoding="utf-8") as f:
        return OrderBundle.model_validate(json.load(f))


def _make_state(bundle: OrderBundle, include_history: bool = True, include_product: bool = True):
    """Build a minimal CaseState dict for testing."""
    return {
        "case_id": "EC_001",
        "input_payload": CaseInput(
            case_id="EC_001",
            customer_request=CustomerRequest(
                language="vi",
                message="Test message",
                claimed_order_id=bundle.order_id,
            ),
            investigation_scope=InvestigationScope(
                include_customer_history=include_history,
                include_product_context=include_product,
            ),
            policy_version="EC_POLICY_V2",
        ),
        "bundle": bundle,
    }


# ────────────────────────────────────────────────
# B1: Basic CustomerAgent logic
# ────────────────────────────────────────────────

class TestCustomerAgentBasic:

    def test_delivered_on_time_no_siblings(self):
        """Single customer, no repeat orders."""
        bundle = _load_bundle("delivered_on_time.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        ctx = result["customer"]
        assert isinstance(ctx, CustomerContext)
        assert ctx.customer_unique_id == "7c396fd4830fd04c85f4a4c32b55e4cb"
        assert ctx.related_order_ids == []
        assert ctx.is_repeat_customer is False

    def test_repeat_customer_with_siblings(self):
        """Customer has 3 sibling orders."""
        bundle = _load_bundle("repeat_customer.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        ctx = result["customer"]
        assert ctx.customer_unique_id == "unique_repeat_abc123"
        assert ctx.is_repeat_customer is True
        assert len(ctx.related_order_ids) == 3
        assert ctx.related_order_ids == ["sib_order_001", "sib_order_002", "sib_order_003"]

    def test_related_order_ids_capped_at_5(self):
        """If >5 siblings, only first 5 returned."""
        bundle = _load_bundle("repeat_customer.json")
        # Inject 7 sibling orders
        bundle.sibling_order_ids = [f"sib_{i:03d}" for i in range(7)]
        state = _make_state(bundle)
        result = run_customer_agent(state)

        ctx = result["customer"]
        assert len(ctx.related_order_ids) == 5
        assert ctx.is_repeat_customer is True  # still True — count BEFORE truncation

    def test_scope_exclude_history(self):
        """include_customer_history=False → related_order_ids empty, but still knows repeat."""
        bundle = _load_bundle("repeat_customer.json")
        state = _make_state(bundle, include_history=False)
        result = run_customer_agent(state)

        ctx = result["customer"]
        assert ctx.customer_unique_id is not None
        assert ctx.related_order_ids == []
        # is_repeat_customer is based on sibling existence, not on scope
        assert ctx.is_repeat_customer is True


# ────────────────────────────────────────────────
# B2: Critical trap — order history must NOT leak
# ────────────────────────────────────────────────

class TestHistoryIsolation:

    def test_no_evidence_from_customer_agent(self):
        """CustomerAgent must never generate evidence_ids."""
        bundle = _load_bundle("repeat_customer.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        handoffs = result["handoffs"]
        assert len(handoffs) == 1
        assert handoffs[0].evidence_ids == []

    def test_sibling_order_not_in_evidence(self):
        """Sibling order IDs must not appear as evidence."""
        bundle = _load_bundle("repeat_customer.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        handoff = result["handoffs"][0]
        for eid in handoff.evidence_ids:
            for sib in bundle.sibling_order_ids:
                assert sib not in eid, f"Sibling {sib} leaked into evidence: {eid}"


# ────────────────────────────────────────────────
# Edge cases
# ────────────────────────────────────────────────

class TestCustomerAgentEdgeCases:

    def test_order_not_found(self):
        """bundle.found=False → empty CustomerContext."""
        bundle = _load_bundle("order_not_found.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        ctx = result["customer"]
        assert ctx.customer_unique_id is None
        assert ctx.related_order_ids == []
        assert ctx.is_repeat_customer is False

    def test_no_items_still_has_customer(self):
        """Order with no items still returns customer context."""
        bundle = _load_bundle("no_items.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        ctx = result["customer"]
        assert ctx.customer_unique_id == "unique_no_items_xyz"
        assert ctx.is_repeat_customer is False

    def test_handoff_structure(self):
        """Handoff has correct from/to agents."""
        bundle = _load_bundle("delivered_on_time.json")
        state = _make_state(bundle)
        result = run_customer_agent(state)

        handoff = result["handoffs"][0]
        assert handoff.from_agent == "customer_agent"
        assert handoff.to_agent == "policy_agent"
        assert handoff.ticket_id == "EC_001"
