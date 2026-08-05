"""
agents/order_audit_agent.py
─────────────────────────────────────────────────────────────────
ROLE: Order & Product Audit Specialist
─────────────────────────────────────────────────────────────────
Persona: Kiểm toán viên đơn hàng — xác minh toàn bộ cấu trúc đơn:
         mặt hàng, người bán, sản phẩm, danh mục, độ phức tạp.

Input  : raw case data (items, sellers, products, categories)
Output : order_report dict ← handoff sang Policy Adjudicator
"""
from __future__ import annotations
import json, time
from core.llm_client import get_client

SYSTEM = """Bạn là Kiểm toán viên Đơn hàng tại Olist, chuyên xác minh cấu trúc và
tính hợp lệ của đơn hàng trong các vụ tranh chấp thương mại điện tử.

Phân tích dữ liệu đơn hàng và trả về JSON hợp lệ theo schema:
{
  "order_complexity": "<simple|multi_item|multi_seller|complex>",
  "item_count": <int>,
  "seller_count": <int>,
  "category_count": <int>,
  "seller_ids": ["<id>", ...],
  "product_ids": ["<id>", ...],
  "category_names": ["<name>", ...],
  "item_ids": ["<order_id>:<item_id>", ...],
  "flags": ["<any anomalies observed>"],
  "assessment": "<1–2 câu nhận xét>"
}
Không thêm text ngoài JSON."""

def _build_user(raw: dict) -> str:
    order_id = raw["order"]["order_id"]
    items    = raw.get("items", [])
    return json.dumps({
        "order_id":    order_id,
        "order_status": raw["order"].get("order_status"),
        "items": [
            {
                "order_item_id": i.get("order_item_id"),
                "product_id":    i.get("product_id"),
                "seller_id":     i.get("seller_id"),
                "price":         i.get("price"),
                "freight_value": i.get("freight_value"),
                "shipping_limit_date": i.get("shipping_limit_date"),
            }
            for i in items
        ],
        "categories": raw.get("categories", []),
        "seller_ids":  raw.get("seller_ids", []),
        "product_ids": raw.get("product_ids", []),
    }, ensure_ascii=False, indent=2)


class OrderAuditAgent:
    """
    LLM Agent — Order & Product Audit Specialist.
    Xác minh cấu trúc đơn hàng, phân tích độ phức tạp.
    """

    def run(self, raw: dict, trace: list) -> dict:
        t0 = time.time()
        order_id    = raw["order"]["order_id"]
        user_prompt = _build_user(raw)

        try:
            client  = get_client()
            llm_out = client.chat_json(SYSTEM, user_prompt, max_tokens=500)
        except Exception as e:
            llm_out = {}
            _log(trace, "order_audit_agent", user_prompt, f"ERROR: {e}", t0)
            return _fallback(raw)

        _log(trace, "order_audit_agent", user_prompt, llm_out, t0)

        items = raw.get("items", [])
        # Authoritative values from Python (LLM may summarise, Python is source of truth)
        return {
            "order_complexity":  llm_out.get("order_complexity", "simple"),
            "item_count":        len(items),
            "seller_count":      len(raw.get("seller_ids", [])),
            "category_count":    len(raw.get("categories", [])),
            # Always use Python-sourced IDs to avoid hallucination
            "seller_ids":        raw.get("seller_ids", [])[:3],
            "product_ids":       raw.get("product_ids", [])[:5],
            "category_names":    raw.get("categories", [])[:5],
            "item_ids":          [f"{order_id}:{i.get('order_item_id','')}"
                                   for i in items][:5],
            "flags":             llm_out.get("flags", []),
            "assessment":        llm_out.get("assessment", ""),
        }


def _fallback(raw: dict) -> dict:
    order_id = raw["order"]["order_id"]
    items    = raw.get("items", [])
    return {
        "order_complexity": "simple",
        "item_count":     len(items),
        "seller_count":   len(raw.get("seller_ids", [])),
        "category_count": len(raw.get("categories", [])),
        "seller_ids":     raw.get("seller_ids", [])[:3],
        "product_ids":    raw.get("product_ids", [])[:5],
        "category_names": raw.get("categories", [])[:5],
        "item_ids":       [f"{order_id}:{i.get('order_item_id','')}" for i in items][:5],
        "flags":          [],
        "assessment":     "Fallback: LLM unavailable.",
    }

def _log(trace: list, agent: str, prompt: str, response, t0: float):
    trace.append({
        "agent":      agent,
        "model":      "llama-3.1-8b-instant",
        "input":      prompt[:600],
        "output":     response,
        "elapsed_ms": round((time.time() - t0) * 1000),
    })
