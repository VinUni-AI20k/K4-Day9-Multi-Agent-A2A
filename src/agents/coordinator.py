"""Coordinator: assign domain work, collect handoffs, then route to policy/verify."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from ..contracts import Handoff
from .customer import CustomerAgent
from .order_product import OrderProductAgent
from .payment import PaymentAgent
from .delivery import DeliveryAgent

QUESTIONS = {
    "customer_agent": "Khách hàng này có lịch sử order nào và có phải khách quay lại không?",
    "order_product_agent": "Order gồm item, seller, product và category nào?",
    "payment_agent": "Tổng payment có đối soát với item và freight không?",
    "delivery_agent": "Order có giao trễ không và seller nào bàn giao trễ?",
}

class CoordinatorAgent:
    """Owns case intake and the domain-agent fan-out contract."""
    def __init__(self, trace: Any | None = None) -> None:
        self.trace = trace

    def dispatch(self, case_id: str, payload: dict[str, Any], bundle: Any) -> tuple[dict[str, Any], list[Handoff]]:
        self._emit("agent_start", case_id=case_id, agent="coordinator_agent")
        include_history = payload.get("investigation_scope", {}).get("include_customer_history", True)
        # These four analyses only read OrderBundle and can run independently.
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                "customer": executor.submit(self._run_worker, case_id, "customer_agent", CustomerAgent().run, bundle, include_history),
                "order_facts": executor.submit(self._run_worker, case_id, "order_product_agent", OrderProductAgent().run, bundle),
                "payment": executor.submit(self._run_worker, case_id, "payment_agent", PaymentAgent().run, bundle),
                "delivery": executor.submit(self._run_worker, case_id, "delivery_agent", DeliveryAgent().run, bundle),
            }
            results = {name: future.result() for name, future in futures.items()}
        handoffs = [
            self._handoff(case_id, "customer_agent", "customer", results["customer"], bundle),
            self._handoff(case_id, "order_product_agent", "order_facts", results["order_facts"], bundle),
            self._handoff(case_id, "payment_agent", "payment", results["payment"], bundle),
            self._handoff(case_id, "delivery_agent", "delivery", results["delivery"], bundle),
        ]
        self._emit("agent_end", case_id=case_id, agent="coordinator_agent")
        return results, handoffs

    def _handoff(self, case_id: str, source: str, key: str, facts: Any, bundle: Any) -> Handoff:
        evidence = [f"order:{bundle.order_id}"] if bundle.found else []
        if source == "order_product_agent":
            evidence += [f"item:{x.order_id}:{x.order_item_id}" for x in bundle.items[:5]]
        elif source == "payment_agent":
            evidence += [f"payment:{x.order_id}:{x.payment_sequential}" for x in bundle.payments[:5]]
        elif source == "delivery_agent":
            evidence += [f"seller:{sid}" for sid in facts.late_handoff_seller_ids]
        self._emit("handoff", case_id=case_id, from_agent=source, to_agent="policy_agent")
        return Handoff(ticket_id=case_id, from_agent=source, to_agent="policy_agent", question=QUESTIONS[source], facts=facts.model_dump(), evidence_ids=evidence, next_suggestion=f"Use {key} facts with the remaining domain handoffs.")

    def _run_worker(self, case_id: str, agent: str, fn, *args):
        self._emit("agent_start", case_id=case_id, agent=agent)
        try:
            return fn(*args)
        finally:
            self._emit("agent_end", case_id=case_id, agent=agent)

    def _emit(self, event: str, **fields: Any) -> None:
        if self.trace:
            self.trace.emit(event, **fields)
