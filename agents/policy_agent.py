"""
agents/policy_agent.py
----------------------
Policy Agent: applies EC_POLICY_V2 rules (Python) and asks the LLM
to produce a `confidence` score with reasoning.

Python handles ALL deterministic logic.
LLM (llama-3.1-8b-instant via Groq, ≤ 10B) is used ONLY for:
  - Assessing confidence (0.0–1.0) based on data completeness
  - Providing qualitative reasoning (logged, not in output schema)

If the LLM call fails the system falls back to a rule-based confidence.
"""

from __future__ import annotations
import json

from core.policy_engine import (
    determine_primary_issue,
    determine_secondary_issues,
    determine_actions,
    build_evidence_ids,
    build_responsible_parties,
    CASE_STATUS_MAP,
)
from core.llm_client import get_llm_client


# ------------------------------------------------------------------
# LLM prompt templates
# ------------------------------------------------------------------

SYSTEM_PROMPT = """You are a quality-assurance agent for an e-commerce dispute resolution system.
Your only job is to assess the CONFIDENCE level (0.0 to 1.0) in a policy decision based on data completeness.

Rules:
- 0.95–1.0 : All key timestamps present, payment reconciled, policy unambiguous.
- 0.80–0.94: Minor data gaps (e.g., missing category or review).
- 0.60–0.79: Significant gaps (e.g., carrier date missing, unreconciled payment).
- 0.40–0.59: Multiple missing fields; decision uncertain.
- < 0.40   : Critical fields missing; decision highly uncertain.

Respond ONLY with valid JSON: {"confidence": <float 0-1>, "reasoning": "<one sentence>"}
Do NOT add any other text."""


def _build_user_prompt(
    order_status: str,
    delivery_variance: float | None,
    reconciled: bool | None,
    primary_issue: str,
    has_carrier_date: bool,
    has_delivered_date: bool,
    num_items: int,
    num_payments: int,
) -> str:
    return json.dumps(
        {
            "order_status":        order_status,
            "delivery_variance_hours": delivery_variance,
            "payment_reconciled":  reconciled,
            "primary_issue":       primary_issue,
            "has_carrier_date":    has_carrier_date,
            "has_delivered_date":  has_delivered_date,
            "num_items":           num_items,
            "num_payments":        num_payments,
        },
        ensure_ascii=False,
        indent=2,
    )


# ------------------------------------------------------------------
# Rule-based fallback confidence
# ------------------------------------------------------------------

def _fallback_confidence(
    delivery_variance: float | None,
    reconciled: bool | None,
    has_carrier_date: bool,
    has_delivered_date: bool,
) -> float:
    score = 1.0
    if not has_delivered_date:
        score -= 0.25
    if not has_carrier_date:
        score -= 0.15
    if reconciled is None:
        score -= 0.10
    if delivery_variance is None:
        score -= 0.15
    return round(max(0.0, min(1.0, score)), 2)


# ------------------------------------------------------------------
# PolicyAgent
# ------------------------------------------------------------------

class PolicyAgent:
    def __init__(self, use_llm: bool = True):
        self.use_llm = use_llm

    def run(
        self,
        order: dict,
        items: list[dict],
        payments: list[dict],
        seller_ids: list[str],
        related_order_ids: list[str],
        categories: list[str],
        delivery_analysis: dict,
        payment_reconciliation: dict,
    ) -> dict:

        order_id     = order.get("order_id", "")
        order_status = order.get("order_status", "")
        payment_total = payment_reconciliation.get("payment_total_brl") or 0.0
        reconciled    = payment_reconciliation.get("reconciled")

        # ── 1. Determine primary issue (Python only) ─────────────────
        (
            primary_issue,
            root_cause_code,
            responsible_party_type,
            refund_amount,
        ) = determine_primary_issue(
            order_status=order_status,
            payment_total=payment_total,
            delivery_analysis=delivery_analysis,
            payment_reconciliation=payment_reconciliation,
            payments=payments,
        )

        # ── 2. Secondary issues (Python only) ────────────────────────
        secondary_issues = determine_secondary_issues(
            items=items,
            payments=payments,
            related_order_ids=related_order_ids,
            categories=categories,
            seller_ids=seller_ids,
        )

        # ── 3. Actions (Python only) ──────────────────────────────────
        actions = determine_actions(primary_issue, secondary_issues)

        # ── 4. Evidence IDs (Python only) ────────────────────────────
        late_seller_ids = delivery_analysis.get("late_handoff_seller_ids", [])
        responsible_sellers = (
            late_seller_ids if responsible_party_type == "seller" else []
        )
        evidence_ids = build_evidence_ids(
            order_id=order_id,
            items=items,
            payments=payments,
            responsible_seller_ids=responsible_sellers,
            root_cause_code=root_cause_code,
        )

        # ── 5. Responsible parties (Python only) ─────────────────────
        responsible_parties = build_responsible_parties(
            primary_issue=primary_issue,
            responsible_party_type=responsible_party_type,
            late_seller_ids=late_seller_ids,
        )

        # ── 6. Responsible party ID string for financial_resolution ──
        if responsible_party_type == "platform":
            responsible_party_id = "OLIST_PLATFORM"
        elif responsible_party_type == "logistics_provider":
            responsible_party_id = "LOGISTICS_PROVIDER"
        elif responsible_party_type == "seller" and late_seller_ids:
            responsible_party_id = late_seller_ids[0]
        else:
            responsible_party_id = None

        # ── 7. Confidence via LLM (or fallback) ──────────────────────
        delivery_variance = delivery_analysis.get("delivery_variance_hours")
        has_carrier_date  = delivery_analysis.get("carrier_handoff_at") is not None
        has_delivered_date = delivery_analysis.get("delivered_at") is not None

        confidence = self._get_confidence(
            order_status=order_status,
            delivery_variance=delivery_variance,
            reconciled=reconciled,
            primary_issue=primary_issue,
            has_carrier_date=has_carrier_date,
            has_delivered_date=has_delivered_date,
            num_items=len(items),
            num_payments=len(payments),
        )

        return {
            "primary_issue":        primary_issue,
            "secondary_issues":     secondary_issues,
            "case_status":          CASE_STATUS_MAP[primary_issue],
            "confidence":           confidence,
            "root_cause_code":      root_cause_code,
            "responsible_party_type": responsible_party_type,
            "responsible_party_id": responsible_party_id,
            "responsible_parties":  responsible_parties,
            "refund_amount":        refund_amount,
            "evidence_ids":         evidence_ids,
            "actions":              actions,
        }

    # ------------------------------------------------------------------
    # LLM confidence assessment
    # ------------------------------------------------------------------

    def _get_confidence(
        self,
        order_status: str,
        delivery_variance: float | None,
        reconciled: bool | None,
        primary_issue: str,
        has_carrier_date: bool,
        has_delivered_date: bool,
        num_items: int,
        num_payments: int,
    ) -> float:

        fallback = _fallback_confidence(
            delivery_variance, reconciled, has_carrier_date, has_delivered_date
        )

        if not self.use_llm:
            return fallback

        try:
            client = get_llm_client()
            user_prompt = _build_user_prompt(
                order_status=order_status,
                delivery_variance=delivery_variance,
                reconciled=reconciled,
                primary_issue=primary_issue,
                has_carrier_date=has_carrier_date,
                has_delivered_date=has_delivered_date,
                num_items=num_items,
                num_payments=num_payments,
            )
            result = client.chat_json(SYSTEM_PROMPT, user_prompt)
            raw_conf = result.get("confidence")
            if raw_conf is not None:
                conf = float(raw_conf)
                conf = max(0.0, min(1.0, conf))
                return round(conf, 2)
        except Exception:
            pass  # Silently fall back to rule-based confidence

        return fallback
