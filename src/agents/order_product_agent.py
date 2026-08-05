"""Order & product agent — OWNED BY PERSON A."""

from __future__ import annotations

from src.agents.base import TraceLogger
from src.data.repository import OlistRepositoryProtocol
from src.domain.order_product import analyze_order_product
from src.types import CaseInput, ItemRow, OrderProductResult


def run_order_product_agent(
    repo: OlistRepositoryProtocol,
    case_input: CaseInput,
    order_id: str,
    items: list[ItemRow],
    trace: TraceLogger,
) -> OrderProductResult:
    include_product = case_input["investigation_scope"]["include_product_context"]
    product_ids: list[str] = []
    category_names: list[str] = []
    if include_product:
        seen_categories: set[str] = set()
        for item in items:
            pid = item["product_id"]
            product_ids.append(pid)
            product = repo.get_product(pid)
            cat_key = product["product_category_name"]
            cat_name = repo.get_category_name(cat_key)
            if cat_name not in seen_categories:
                seen_categories.add(cat_name)
                category_names.append(cat_name)
    result = analyze_order_product(order_id, items, product_ids, category_names)
    trace.log(
        case_id=case_input["case_id"],
        agent="order_product",
        action="analyze",
        input_data={"order_id": order_id, "include_product": include_product},
        output_data=dict(result),
    )
    return result
