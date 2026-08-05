"""
agents/verifier.py
------------------
Verifier Agent: validates the assembled output JSON before writing to disk.

Checks:
  - confidence ∈ [0, 1]
  - case_status ∈ {action_required, no_action}
  - All array caps enforced (order_ids≤5, item_ids≤5, seller_ids≤3,
    payment_ids≤5, related_order_ids≤5, product_ids≤5, categories≤5,
    ranked_causes≤3, responsible_parties≤3, evidence_ids≤20, actions≤5)
  - evidence_id format validation
  - null handling for no-item orders

NO LLM.
"""

from __future__ import annotations
import re

# ------------------------------------------------------------------
# Array size limits per spec
# ------------------------------------------------------------------
LIMITS = {
    "order_ids":            5,
    "item_ids":             5,
    "seller_ids":           3,
    "payment_ids":          5,
    "related_order_ids":    5,
    "product_ids":          5,
    "category_names":       5,
    "ranked_causes":        3,
    "responsible_parties":  3,
    "evidence_ids":         20,
    "resolution_actions":   5,
}

VALID_STATUSES = {"action_required", "no_action"}

EVIDENCE_PATTERN = re.compile(
    r"^(order:[a-z0-9]+|item:[a-z0-9]+:\d+|payment:[a-z0-9]+:\d+|seller:[a-z0-9]+|policy:[A-Z_]+)$"
)


class Verifier:
    def validate(self, output: dict) -> dict:
        """
        Validate and sanitize the output dict in-place.
        Returns the corrected dict.
        """
        out = output  # mutate in place

        # ── case_assessment ──────────────────────────────────────────
        ca = out.get("case_assessment", {})
        conf = ca.get("confidence", 0.0)
        if not isinstance(conf, (int, float)):
            conf = 0.0
        ca["confidence"] = round(max(0.0, min(1.0, float(conf))), 2)

        if ca.get("case_status") not in VALID_STATUSES:
            ca["case_status"] = "no_action"

        if not isinstance(ca.get("secondary_issues"), list):
            ca["secondary_issues"] = []

        # ── affected_entities ────────────────────────────────────────
        ae = out.get("affected_entities", {})
        ae["order_ids"]   = _cap(ae.get("order_ids",   []), LIMITS["order_ids"])
        ae["item_ids"]    = _cap(ae.get("item_ids",    []), LIMITS["item_ids"])
        ae["seller_ids"]  = _cap(ae.get("seller_ids",  []), LIMITS["seller_ids"])
        ae["payment_ids"] = _cap(ae.get("payment_ids", []), LIMITS["payment_ids"])

        # ── customer_context ─────────────────────────────────────────
        cc = out.get("customer_context", {})
        cc["related_order_ids"] = _cap(
            cc.get("related_order_ids", []), LIMITS["related_order_ids"]
        )

        # ── product_context ──────────────────────────────────────────
        pc = out.get("product_context", {})
        pc["product_ids"]    = _cap(pc.get("product_ids",    []), LIMITS["product_ids"])
        pc["category_names"] = _cap(pc.get("category_names", []), LIMITS["category_names"])

        # ── root_cause_analysis ──────────────────────────────────────
        rca = out.get("root_cause_analysis", {})
        rca["ranked_causes"]       = _cap(rca.get("ranked_causes",       []), LIMITS["ranked_causes"])
        rca["responsible_parties"] = _cap(rca.get("responsible_parties", []), LIMITS["responsible_parties"])

        # ── evidence_ids ─────────────────────────────────────────────
        raw_ev = out.get("evidence_ids", [])
        validated_ev = [e for e in raw_ev if _valid_evidence(e)]
        out["evidence_ids"] = _cap(validated_ev, LIMITS["evidence_ids"])

        # ── resolution_actions ───────────────────────────────────────
        out["resolution_actions"] = _cap(
            out.get("resolution_actions", []), LIMITS["resolution_actions"]
        )

        # ── delivery_analysis: ensure list fields are lists ──────────
        da = out.get("delivery_analysis", {})
        if not isinstance(da.get("seller_handoff_analysis"), list):
            da["seller_handoff_analysis"] = []
        if not isinstance(da.get("late_handoff_seller_ids"), list):
            da["late_handoff_seller_ids"] = []

        # ── financial_resolution: refund ≥ 0 & exact schema ───────────
        fr = out.get("financial_resolution", {})
        refund = fr.get("recommended_refund_brl", 0.0)
        if refund is None:
            refund = 0.0
        out["financial_resolution"] = {
            "currency": "BRL",
            "recommended_refund_brl": round(max(0.0, float(refund)), 2),
        }

        return out


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _cap(lst: list, limit: int) -> list:
    if not isinstance(lst, list):
        return []
    return lst[:limit]


def _valid_evidence(ev: str) -> bool:
    if not isinstance(ev, str):
        return False
    return bool(EVIDENCE_PATTERN.match(ev))
