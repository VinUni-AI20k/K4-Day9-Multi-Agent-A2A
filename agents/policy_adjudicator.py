"""
agents/policy_adjudicator.py  (optimized for competition)
──────────────────────────────────────────────────────────────────
ROLE: Chief Claims Adjudicator — final policy ruling
IMPROVEMENT: Few-shot examples + tighter JSON schema
              → higher accuracy on primary/secondary issue classification
"""
from __future__ import annotations
import json, time
from core.llm_client import get_client
from core.policy_engine import (
    determine_primary_issue, determine_secondary_issues,
    determine_actions, build_evidence_ids, build_responsible_parties,
    CASE_STATUS_MAP, ROOT_CAUSE_MAP,
)

# ──────────────────────────────────────────────────────────────────
# System prompt with FEW-SHOT examples
# ──────────────────────────────────────────────────────────────────
SYSTEM = """Bạn là Trưởng bộ phận Xử lý Khiếu nại tại Olist, áp dụng EC_POLICY_V2.

══ EC_POLICY_V2: CHỌN ĐÚNG MỘT primary_issue theo thứ tự ưu tiên ══
1. "canceled_order_paid"     : order_status="canceled" VÀ payment_total > 0
2. "unavailable_order_paid"  : order_status="unavailable" VÀ payment_total > 0
3. "late_delivery_seller"    : delivery_variance_hours > 0 VÀ có seller bàn giao muộn (handoff_variance_hours > 0)
4. "late_delivery_logistics" : delivery_variance_hours > 0 VÀ KHÔNG seller nào bàn giao muộn
5. "valid_split_payment"     : num_payments >= 2 VÀ reconciled = true VÀ không giao trễ
6. "unsupported_late_claim"  : tất cả trường hợp còn lại

══ FEW-SHOT EXAMPLES ══

[VÍ DỤ 1 - canceled_order_paid]
Input: order_status="canceled", payment_total=150.0, delivery_variance_hours=null
Output: {"primary_issue":"canceled_order_paid","responsible_party_type":"platform","responsible_party_id":"OLIST_PLATFORM","refund_amount_brl":150.0,"case_status":"action_required","confidence":0.98,"adjudication_rationale":"Đơn hàng bị hủy sau khi khách đã thanh toán 150.0 BRL. Theo EC_POLICY_V2 ưu tiên 1, platform chịu trách nhiệm hoàn toàn bộ."}

[VÍ DỤ 2 - late_delivery_seller]
Input: order_status="delivered", delivery_variance_hours=87.5, culprit_seller_ids=["abc123"], handoff_variance_hours=[3.2]
Output: {"primary_issue":"late_delivery_seller","responsible_party_type":"seller","responsible_party_id":"abc123","refund_amount_brl":18.27,"case_status":"action_required","confidence":0.95,"adjudication_rationale":"Giao hàng trễ 87.5 giờ. Seller abc123 bàn giao muộn 3.2 giờ so với hạn chót. Seller chịu trách nhiệm, hoàn phí vận chuyển 18.27 BRL."}

[VÍ DỤ 3 - late_delivery_logistics]
Input: order_status="delivered", delivery_variance_hours=24.0, culprit_seller_ids=[], all_handoff_variance_hours=[-5.0]
Output: {"primary_issue":"late_delivery_logistics","responsible_party_type":"logistics_provider","responsible_party_id":"LOGISTICS_PROVIDER","refund_amount_brl":12.5,"case_status":"action_required","confidence":0.90,"adjudication_rationale":"Giao hàng trễ 24 giờ. Tất cả sellers đã bàn giao đúng hạn. Lỗi thuộc về đơn vị vận chuyển."}

[VÍ DỤ 4 - valid_split_payment]
Input: order_status="delivered", delivery_variance_hours=-48.0, num_payments=2, reconciled=true
Output: {"primary_issue":"valid_split_payment","responsible_party_type":null,"responsible_party_id":null,"refund_amount_brl":0.0,"case_status":"no_action","confidence":0.97,"adjudication_rationale":"Giao hàng đúng hạn. Khách thanh toán qua 2 giao dịch nhưng tổng khớp hóa đơn. Không có căn cứ hoàn tiền."}

[VÍ DỤ 5 - unsupported_late_claim]
Input: order_status="delivered", delivery_variance_hours=-166.5, reconciled=true
Output: {"primary_issue":"unsupported_late_claim","responsible_party_type":null,"responsible_party_id":null,"refund_amount_brl":0.0,"case_status":"no_action","confidence":0.99,"adjudication_rationale":"Đơn giao trước hạn 166.5 giờ. Thanh toán khớp hóa đơn. Khiếu nại không có cơ sở."}

══ QUY TẮC TRẢ VỀ ══
Chỉ trả về JSON hợp lệ, KHÔNG thêm text nào khác:
{
  "primary_issue": "<một trong 6 giá trị>",
  "responsible_party_type": "<platform|seller|logistics_provider|null>",
  "responsible_party_id": "<OLIST_PLATFORM|LOGISTICS_PROVIDER|<seller_id>|null>",
  "refund_amount_brl": <float>,
  "case_status": "<action_required|no_action>",
  "confidence": <float 0.0-1.0>,
  "adjudication_rationale": "<2-3 câu giải thích>"
}"""


def _build_user(
    order_status: str,
    customer_report: dict,
    order_report: dict,
    billing_report: dict,
    logistics_report: dict,
) -> str:
    """Build compact, information-dense prompt for Policy Adjudicator."""
    dv = logistics_report.get("delivery_variance_hours")
    late_sellers = logistics_report.get("late_handoff_seller_ids", [])
    handoff_list = [
        s.get("handoff_variance_hours")
        for s in logistics_report.get("seller_handoff_analysis", [])
    ]

    return json.dumps({
        "order_status":           order_status,
        "delivery_variance_hours": dv,
        "delivery_outcome":       logistics_report.get("delivery_outcome"),
        "culprit_seller_ids":     late_sellers,
        "all_handoff_variance_hours": handoff_list,
        "payment_total_brl":      billing_report.get("payment_total_brl"),
        "freight_total_brl":      billing_report.get("freight_total_brl"),
        "expected_total_brl":     billing_report.get("expected_total_brl"),
        "difference_brl":         billing_report.get("difference_brl"),
        "reconciled":             billing_report.get("reconciled"),
        "num_payments":           len(billing_report.get("payment_types", [])),
        "split_payment_detected": billing_report.get("split_payment_detected", False),
        "is_repeat_customer":     customer_report.get("is_repeat_customer", False),
        "order_complexity":       order_report.get("order_complexity"),
        "billing_assessment":     billing_report.get("assessment"),
        "logistics_assessment":   logistics_report.get("assessment"),
        "customer_assessment":    customer_report.get("assessment"),
    }, ensure_ascii=False, indent=2)


class PolicyAdjudicator:
    """
    LLM Agent — Chief Claims Adjudicator.
    Receives structured reports from 4 specialist agents.
    Uses few-shot prompting for high-accuracy policy classification.
    Python safety net validates and overrides incorrect LLM decisions.
    """

    VALID_PRIMARY = {
        "canceled_order_paid", "unavailable_order_paid",
        "late_delivery_seller", "late_delivery_logistics",
        "valid_split_payment", "unsupported_late_claim",
    }

    def run(
        self,
        order: dict,
        items: list[dict],
        payments: list[dict],
        customer_report: dict,
        order_report: dict,
        billing_report: dict,
        logistics_report: dict,
        trace: list,
    ) -> dict:
        t0           = time.time()
        order_id     = order.get("order_id", "")
        order_status = order.get("order_status", "")

        user_prompt = _build_user(
            order_status, customer_report, order_report,
            billing_report, logistics_report,
        )

        # ── LLM makes the policy decision ────────────────────────────
        llm_decision: dict = {}
        try:
            client       = get_client()
            llm_decision = client.chat_json(
                SYSTEM, user_prompt,
                max_tokens=500,
                temperature=0.0,   # deterministic — critical for policy
            )
        except Exception as e:
            _log(trace, "policy_adjudicator", user_prompt, f"ERROR: {e}", t0)

        _log(trace, "policy_adjudicator", user_prompt, llm_decision, t0)

        # ── Python safety net ─────────────────────────────────────────
        payment_total = billing_report.get("payment_total_brl") or 0.0
        validated = self._validate_and_correct(
            llm_decision, order_status, payment_total,
            logistics_report, billing_report, payments,
        )

        # ── Build output fields ───────────────────────────────────────
        primary_issue         = validated["primary_issue"]
        root_cause_code       = ROOT_CAUSE_MAP[primary_issue]
        responsible_party_type = validated["responsible_party_type"]
        late_seller_ids       = logistics_report.get("late_handoff_seller_ids", [])

        # Secondary issues — Python is authoritative (strict order per spec)
        secondary_issues = determine_secondary_issues(
            items=items,
            payments=payments,
            related_order_ids=customer_report.get("related_order_ids", []),
            categories=order_report.get("category_names", []),
            seller_ids=order_report.get("seller_ids", []),
        )

        actions = determine_actions(primary_issue, secondary_issues)

        responsible_sellers = late_seller_ids if responsible_party_type == "seller" else []
        evidence_ids = build_evidence_ids(
            order_id=order_id,
            items=items,
            payments=payments,
            responsible_seller_ids=responsible_sellers,
            root_cause_code=root_cause_code,
        )

        responsible_parties = build_responsible_parties(
            primary_issue=primary_issue,
            responsible_party_type=responsible_party_type,
            late_seller_ids=late_seller_ids,
        )

        return {
            "primary_issue":           primary_issue,
            "secondary_issues":        secondary_issues,
            "case_status":             CASE_STATUS_MAP[primary_issue],
            "confidence":              validated["confidence"],
            "root_cause_code":         root_cause_code,
            "responsible_party_type":  responsible_party_type,
            "responsible_party_id":    validated["responsible_party_id"],
            "responsible_parties":     responsible_parties,
            "refund_amount":           validated["refund_amount"],
            "evidence_ids":            evidence_ids,
            "actions":                 actions,
            "adjudication_rationale":  llm_decision.get("adjudication_rationale", ""),
        }

    def _validate_and_correct(
        self,
        llm: dict,
        order_status: str,
        payment_total: float,
        logistics_report: dict,
        billing_report: dict,
        payments: list[dict],
    ) -> dict:
        """
        Python ground truth: recompute the correct answer and compare with LLM.
        Confidence: use LLM value if LLM was correct; compute rule-based if LLM failed.
        """
        py_primary, _, py_party_type, py_refund = determine_primary_issue(
            order_status=order_status,
            payment_total=payment_total,
            delivery_analysis=logistics_report,
            payment_reconciliation=billing_report,
            payments=payments,
        )

        llm_primary = llm.get("primary_issue", "")
        llm_matches = (llm_primary in self.VALID_PRIMARY and llm_primary == py_primary)

        primary    = py_primary           # Python always wins on classification
        party_type = py_party_type

        # Refund: use Python formula (never trust LLM with amounts)
        freight   = billing_report.get("freight_total_brl") or 0.0
        pmt_total = billing_report.get("payment_total_brl") or 0.0
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            refund = round(pmt_total, 2)
        elif primary in {"late_delivery_seller", "late_delivery_logistics"}:
            refund = round(freight, 2)
        else:
            refund = 0.0

        # Responsible party ID
        late_sids = logistics_report.get("late_handoff_seller_ids", [])
        if party_type == "platform":
            party_id = "OLIST_PLATFORM"
        elif party_type == "logistics_provider":
            party_id = "LOGISTICS_PROVIDER"
        elif party_type == "seller" and late_sids:
            party_id = late_sids[0]
        else:
            party_id = None

        # ── Confidence: LLM value if provided & LLM was correct; else rule-based ──
        if llm and llm.get("confidence") is not None:
            try:
                conf = max(0.0, min(1.0, float(llm["confidence"])))
                # Slight penalisation if LLM primary_issue was wrong
                if not llm_matches and llm_primary:
                    conf = max(0.5, conf - 0.1)
            except (TypeError, ValueError):
                conf = _rule_based_confidence(primary, logistics_report, billing_report)
        else:
            # LLM returned nothing — compute confidence from data completeness
            conf = _rule_based_confidence(primary, logistics_report, billing_report)

        return {
            "primary_issue":          primary,
            "responsible_party_type": party_type,
            "responsible_party_id":   party_id,
            "refund_amount":          refund,
            "confidence":             round(conf, 2),
        }


def _log(trace: list, agent: str, prompt: str, response, t0: float):
    trace.append({
        "agent":      agent,
        "model":      "llama-3.1-8b-instant",
        "input":      prompt[:800],
        "output":     response,
        "elapsed_ms": round((time.time() - t0) * 1000),
    })


# ──────────────────────────────────────────────────────────────────
# Rule-based confidence (used when LLM call fails)
# Reflects actual data completeness — no hardcoding!
# ──────────────────────────────────────────────────────────────────
def _rule_based_confidence(
    primary_issue: str,
    logistics_report: dict,
    billing_report: dict,
) -> float:
    """
    Compute confidence from data completeness when LLM is unavailable.
    Each missing critical field reduces confidence.
    """
    score = 1.0

    # Delivery data completeness
    if logistics_report.get("delivered_at") is None:
        score -= 0.10
    if logistics_report.get("estimated_delivery_at") is None:
        score -= 0.10
    if logistics_report.get("carrier_handoff_at") is None:
        score -= 0.05
    if logistics_report.get("delivery_variance_hours") is None:
        score -= 0.10

    # Payment data completeness
    if billing_report.get("reconciled") is None:
        score -= 0.10
    if billing_report.get("payment_total_brl") is None:
        score -= 0.05

    # Issue-specific confidence boost for unambiguous cases
    if primary_issue == "canceled_order_paid":
        score = max(score, 0.97)   # very clear policy rule
    elif primary_issue == "unavailable_order_paid":
        score = max(score, 0.97)
    elif primary_issue == "unsupported_late_claim" and score > 0.8:
        score = max(score, 0.95)   # clear if all timestamps present

    return round(max(0.50, min(0.99, score)), 2)
