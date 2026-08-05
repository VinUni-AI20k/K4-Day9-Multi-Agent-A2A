"""
agents/billing_agent.py
─────────────────────────────────────────────────────────────────
ROLE: Billing Auditor (Financial Analyst)
─────────────────────────────────────────────────────────────────
Persona: Kiểm toán viên Tài chính — đối soát hóa đơn và thanh toán,
         phát hiện bất thường về số tiền, hình thức thanh toán.

Python đã tính toán chính xác tất cả số liệu tài chính.
LLM nhận số liệu đã tính → đánh giá ngữ nghĩa, phát hiện bất thường,
đưa ra nhận xét nghiệp vụ.

Input  : items, payments + pre-calculated reconciliation (từ calculator.py)
Output : billing_report dict ← handoff sang Policy Adjudicator
"""
from __future__ import annotations
import json, time
from core.llm_client import get_client
from core.calculator import calculate_payment

SYSTEM = """Bạn là Kiểm toán viên Tài chính cấp cao tại Olist, phụ trách xác minh
tính hợp lệ của các giao dịch thanh toán trong tranh chấp thương mại điện tử.

Bạn nhận được số liệu đã được hệ thống tính toán chính xác. Nhiệm vụ của bạn:
1. Xác nhận tình trạng đối soát (reconciliation)
2. Nhận diện các hình thức thanh toán đặc biệt
3. Phát hiện bất thường nếu có
4. Đưa ra nhận xét nghiệp vụ

Chỉ trả về JSON hợp lệ:
{
  "billing_status": "<reconciled|unreconciled|no_items>",
  "payment_anomaly": <true/false>,
  "split_payment_detected": <true/false>,
  "anomaly_description": "<mô tả hoặc null>",
  "payment_types_summary": "<tóm tắt hình thức thanh toán>",
  "recommendation": "<continue_investigation|escalate_to_finance|no_action>",
  "assessment": "<1–2 câu nhận xét chuyên môn>"
}"""

def _build_user(recon: dict, payments: list[dict]) -> str:
    return json.dumps({
        "pre_calculated_reconciliation": {
            "item_total_brl":     recon.get("item_total_brl"),
            "freight_total_brl":  recon.get("freight_total_brl"),
            "expected_total_brl": recon.get("expected_total_brl"),
            "payment_total_brl":  recon.get("payment_total_brl"),
            "difference_brl":     recon.get("difference_brl"),
            "reconciled":         recon.get("reconciled"),
            "currency":           "BRL",
        },
        "payment_records": [
            {
                "sequential":    p.get("payment_sequential"),
                "type":          p.get("payment_type"),
                "installments":  p.get("payment_installments"),
                "value_brl":     p.get("payment_value"),
            }
            for p in payments
        ],
        "payment_count": len(payments),
    }, ensure_ascii=False, indent=2)


class BillingAgent:
    """
    LLM Agent — Billing Auditor.
    Nhận số liệu từ Python calculator → đánh giá nghiệp vụ tài chính.
    """

    def run(self, raw: dict, trace: list) -> dict:
        t0       = time.time()
        items    = raw.get("items", [])
        payments = raw.get("payments", [])

        # Python tính toán chính xác (không để LLM tính số)
        recon = calculate_payment(items, payments)

        user_prompt = _build_user(recon, payments)

        try:
            client  = get_client()
            llm_out = client.chat_json(SYSTEM, user_prompt, max_tokens=400)
        except Exception as e:
            llm_out = {}
            _log(trace, "billing_agent", user_prompt, f"ERROR: {e}", t0)
            return {**recon, **_default_llm_fields(recon, payments)}

        _log(trace, "billing_agent", user_prompt, llm_out, t0)

        # Python numbers are authoritative; LLM adds qualitative context
        return {
            **recon,   # item_total_brl, freight_total_brl, etc.  — from Python
            "billing_status":         llm_out.get("billing_status", _billing_status(recon)),
            "payment_anomaly":        bool(llm_out.get("payment_anomaly", False)),
            "split_payment_detected": len(payments) >= 2,   # override: Python is truth
            "anomaly_description":    llm_out.get("anomaly_description"),
            "payment_types_summary":  llm_out.get("payment_types_summary", ""),
            "recommendation":         llm_out.get("recommendation", "continue_investigation"),
            "assessment":             llm_out.get("assessment", ""),
        }


def _billing_status(recon: dict) -> str:
    if recon.get("reconciled") is None:
        return "no_items"
    return "reconciled" if recon.get("reconciled") else "unreconciled"

def _default_llm_fields(recon: dict, payments: list) -> dict:
    return {
        "billing_status":         _billing_status(recon),
        "payment_anomaly":        False,
        "split_payment_detected": len(payments) >= 2,
        "anomaly_description":    None,
        "payment_types_summary":  "",
        "recommendation":         "continue_investigation",
        "assessment":             "Fallback: LLM unavailable.",
    }

def _log(trace: list, agent: str, prompt: str, response, t0: float):
    trace.append({
        "agent":      agent,
        "model":      "llama-3.1-8b-instant",
        "input":      prompt[:600],
        "output":     response,
        "elapsed_ms": round((time.time() - t0) * 1000),
    })
