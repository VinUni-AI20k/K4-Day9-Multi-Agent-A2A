"""
agents/logistics_agent.py
─────────────────────────────────────────────────────────────────
ROLE: Logistics Investigation Specialist
─────────────────────────────────────────────────────────────────
Persona: Điều tra viên Vận chuyển — truy vết timeline giao hàng,
         xác định bên chịu trách nhiệm cho sự cố logistics.

Python đã tính toán chính xác tất cả mốc thời gian và độ lệch.
LLM nhận số liệu → đưa ra kết luận điều tra logistics.

Input  : order timestamps + pre-calculated delivery analysis
Output : logistics_report dict ← handoff sang Policy Adjudicator
"""
from __future__ import annotations
import json, time
from core.llm_client import get_client
from core.calculator import calculate_delivery

SYSTEM = """Bạn là Điều tra viên Vận chuyển cấp cao tại Olist, chuyên điều tra
các sự cố trong chuỗi logistics: từ seller bàn giao hàng đến carrier nhận,
đến khi hàng tới tay khách hàng.

Bạn nhận được số liệu timeline đã tính toán chính xác (đơn vị: giờ).
Quy tắc nghiệp vụ bạn cần biết:
- delivery_variance_hours > 0 → giao hàng TRỄ hơn dự kiến
- handoff_variance_hours > 0 → seller bàn giao MUỘn hơn hạn chót (seller có lỗi)
- handoff_variance_hours <= 0 → seller bàn giao đúng hạn (carrier/logistics có lỗi)

Chỉ trả về JSON hợp lệ:
{
  "delivery_outcome": "<on_time|late_delivery|data_unavailable>",
  "delay_hours": <float hoặc null>,
  "culprit": "<none|seller|logistics_carrier|unknown>",
  "culprit_seller_ids": ["<seller_id>", ...],
  "severity": "<none|minor|moderate|severe>",
  "evidence_summary": "<1–2 câu mô tả bằng chứng>",
  "assessment": "<1–2 câu kết luận điều tra>"
}"""

def _build_user(delivery: dict) -> str:
    return json.dumps({
        "delivered_at":            delivery.get("delivered_at"),
        "estimated_delivery_at":   delivery.get("estimated_delivery_at"),
        "carrier_handoff_at":      delivery.get("carrier_handoff_at"),
        "delivery_variance_hours": delivery.get("delivery_variance_hours"),
        "interpretation":          (
            "Số dương = giao TRỄ, số âm = giao SỚM hơn dự kiến"
        ),
        "seller_handoff_analysis": delivery.get("seller_handoff_analysis", []),
        "late_handoff_seller_ids": delivery.get("late_handoff_seller_ids", []),
    }, ensure_ascii=False, indent=2)


class LogisticsAgent:
    """
    LLM Agent — Logistics Investigation Specialist.
    Nhận delivery metrics từ Python → kết luận ai có lỗi vận chuyển.
    """

    def run(self, raw: dict, trace: list) -> dict:
        t0 = time.time()

        # Python tính toán chính xác mốc thời gian
        delivery = calculate_delivery(raw.get("order", {}), raw.get("items", []))

        user_prompt = _build_user(delivery)

        try:
            client  = get_client()
            llm_out = client.chat_json(SYSTEM, user_prompt, max_tokens=500)
        except Exception as e:
            llm_out = {}
            _log(trace, "logistics_agent", user_prompt, f"ERROR: {e}", t0)
            return {**delivery, **_default_llm_fields(delivery)}

        _log(trace, "logistics_agent", user_prompt, llm_out, t0)

        # Python-calculated fields are authoritative
        dv = delivery.get("delivery_variance_hours")
        return {
            **delivery,  # all Python-calculated timestamps & variances
            "delivery_outcome":   llm_out.get("delivery_outcome",
                                    "late_delivery" if (dv and dv > 0) else "on_time"),
            "culprit":            llm_out.get("culprit", "none"),
            # Always use Python-identified late sellers (not LLM's guess)
            "culprit_seller_ids": delivery.get("late_handoff_seller_ids", []),
            "severity":           llm_out.get("severity", "none"),
            "evidence_summary":   llm_out.get("evidence_summary", ""),
            "assessment":         llm_out.get("assessment", ""),
        }


def _default_llm_fields(delivery: dict) -> dict:
    dv = delivery.get("delivery_variance_hours")
    return {
        "delivery_outcome":   "late_delivery" if (dv and dv > 0) else "on_time",
        "culprit":            "seller" if delivery.get("late_handoff_seller_ids") else
                              ("logistics_carrier" if (dv and dv > 0) else "none"),
        "culprit_seller_ids": delivery.get("late_handoff_seller_ids", []),
        "severity":           "none",
        "evidence_summary":   "",
        "assessment":         "Fallback: LLM unavailable.",
    }

def _log(trace: list, agent: str, prompt: str, response, t0: float):
    trace.append({
        "agent":      agent,
        "model":      "llama-3.1-8b-instant",
        "input":      prompt[:600],
        "output":     response,
        "elapsed_ms": round((time.time() - t0) * 1000),
    })
