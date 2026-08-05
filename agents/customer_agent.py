"""
agents/customer_agent.py  (optimized)
──────────────────────────────────────────────────────────────────
ROLE: Customer Relations Officer
LLM role: xác nhận customer identity, đánh giá rủi ro, tóm tắt lịch sử.
Impact on score: customer_context.related_order_ids, secondary_issue repeat_customer
"""
from __future__ import annotations
import json, time
from core.llm_client import get_client

SYSTEM = """Bạn là Chuyên viên Quan hệ Khách hàng tại Olist.
Nhiệm vụ: xác nhận danh tính khách hàng và tóm tắt lịch sử mua hàng.

Trả về JSON (không thêm text khác):
{
  "customer_unique_id": "<string hoặc null>",
  "is_repeat_customer": <true nếu có related_order_ids, ngược lại false>,
  "order_history_count": <số đơn trong related_order_ids>,
  "related_order_ids": ["<id>", ...],
  "customer_risk_profile": "<low|medium|high>",
  "assessment": "<1 câu tóm tắt>"
}"""

def _build_user(raw: dict) -> str:
    related = raw.get("related_order_ids", [])
    customer = raw.get("customer", {})
    return json.dumps({
        "customer_unique_id":  raw.get("customer_unique_id"),
        "customer_city":       customer.get("customer_city"),
        "customer_state":      customer.get("customer_state"),
        "related_order_ids":   related[:5],
        "related_order_count": len(related),
        "current_order_id":    raw["order"].get("order_id"),
        "current_order_status": raw["order"].get("order_status"),
    }, ensure_ascii=False, indent=2)


class CustomerAgent:
    """LLM Agent — Customer Relations Officer."""

    def run(self, raw: dict, trace: list) -> dict:
        t0 = time.time()

        # Python-authoritative values (LLM must not override these)
        customer_unique_id = raw.get("customer_unique_id") or None
        related_order_ids  = raw.get("related_order_ids", [])[:5]

        user_prompt = _build_user(raw)
        llm_out: dict = {}
        try:
            llm_out = get_client().chat_json(SYSTEM, user_prompt,
                                              max_tokens=300, temperature=0.0)
        except Exception as e:
            _log(trace, "customer_agent", user_prompt, f"ERROR: {e}", t0)
            return _result(customer_unique_id, related_order_ids, fallback=True)

        _log(trace, "customer_agent", user_prompt, llm_out, t0)

        # Python IDs are authoritative; only take qualitative fields from LLM
        return _result(
            customer_unique_id=customer_unique_id,
            related_order_ids=related_order_ids,
            risk_profile=llm_out.get("customer_risk_profile", "low"),
            assessment=llm_out.get("assessment", ""),
        )


def _result(customer_unique_id, related_order_ids,
            risk_profile="low", assessment="", fallback=False) -> dict:
    return {
        "customer_unique_id":    customer_unique_id,
        "is_repeat_customer":    len(related_order_ids) > 0,
        "related_order_ids":     related_order_ids,
        "customer_risk_profile": risk_profile,
        "assessment":            assessment if not fallback else "Fallback: LLM unavailable.",
    }

def _log(trace, agent, prompt, response, t0):
    trace.append({"agent": agent, "model": "llama-3.1-8b-instant",
                  "input": prompt[:500], "output": response,
                  "elapsed_ms": round((time.time()-t0)*1000)})
