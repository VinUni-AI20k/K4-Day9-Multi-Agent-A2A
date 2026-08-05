"""Thin LLM wrapper around the immutable deterministic policy decision."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.policy.rules import DecisionResult, build_evidence_ids, decide


class PolicyAgent:
    """Integrate the deterministic engine with CaseState, LLM and tracing.

    The primary interface is ``run(state)`` as required by the graph. Keyword
    arguments are retained temporarily so M4 fixtures can run before M1's graph
    and shared contracts are merged.
    """

    def __init__(self, llm: Any | None = None, trace: Any | None = None) -> None:
        self.llm = llm
        self.trace = trace
        self.prompt = (Path(__file__).parents[2] / "prompts" / "policy.md").read_text(encoding="utf-8")

    def run(self, state: Any | None = None, **legacy: Any) -> tuple[Any, Any]:
        """Create a locked policy decision and hand it to the verifier.

        Expected state keys follow ``CaseState`` in SYSTEM_DESIGN.md: case_id,
        bundle, customer, order_facts, payment and delivery.
        """
        values = _state_values(state, legacy)
        ticket_id = values["case_id"]
        bundle = values["bundle"]
        customer = values["customer"]
        order_facts = values["order_facts"]
        payment = values["payment"]
        delivery = values["delivery"]

        self._emit("agent_start", ticket_id=ticket_id, agent="policy_agent")
        deterministic = decide(order_facts, payment, delivery, customer, bundle=bundle)
        rationale = "Decision selected by deterministic EC_POLICY_V2 rules."
        conflicts: list[str] = []
        llm_errors: list[str] = []

        if self.llm is not None:
            payload = {
                "facts": {
                    "customer": _dump(customer), "order": _dump(order_facts),
                    "payment": _dump(payment), "delivery": _dump(delivery),
                },
                "locked_decision": deterministic.model_dump(),
            }
            try:
                response = _call_llm(self.llm, self.prompt + "\n\n" + json.dumps(payload, ensure_ascii=False, default=str))
                parsed = _parse_response(response)
                rationale = str(parsed.get("rationale") or rationale)
                conflicts = [str(x) for x in parsed.get("conflicts", []) if str(x).strip()]
            except Exception as exc:
                # A provider outage must not permit the LLM to block a
                # deterministic dispute decision; verifier/trace retain auditability.
                llm_errors = [f"LLM unavailable: {type(exc).__name__}"]
                self._emit("llm_error", ticket_id=ticket_id, agent="policy_agent", error=type(exc).__name__)

        final = decide(
            order_facts, payment, delivery, customer, bundle=bundle,
            llm_flagged_conflict=bool(conflicts), rationale=rationale,
        )
        handoff_data = {
            "ticket_id": ticket_id,
            "from_agent": "policy_agent",
            "to_agent": "verifier_agent",
            "question": "Verify the EC_POLICY_V2 decision against grounded evidence.",
            "facts": final.model_dump(),
            "evidence_ids": build_evidence_ids(bundle, final),
            "missing_or_conflicting": conflicts + llm_errors,
            "next_suggestion": "Run verifier gates G1-G9; do not alter source evidence.",
        }
        decision = _to_decision_contract(final)
        handoff = _to_handoff_contract(handoff_data)
        self._emit(
            "policy_decision", ticket_id=ticket_id, agent="policy_agent",
            primary_issue=final.primary_issue, confidence=final.confidence,
            recommended_refund_brl=final.recommended_refund_brl,
        )
        self._emit("handoff", ticket_id=ticket_id, from_agent="policy_agent", to_agent="verifier_agent")
        self._emit("agent_end", ticket_id=ticket_id, agent="policy_agent")
        return decision, handoff

    def _emit(self, event: str, **fields: Any) -> None:
        if self.trace is not None:
            self.trace.emit(event, **fields)


def _state_values(state: Any | None, legacy: dict[str, Any]) -> dict[str, Any]:
    if state is not None:
        required = ("case_id", "bundle", "customer", "order_facts", "payment", "delivery")
        missing = [key for key in required if key not in state]
        if missing:
            raise ValueError(f"PolicyAgent state is missing keys: {', '.join(missing)}")
        return {key: state[key] for key in required}
    # Temporary compatibility for isolated M4 tests written before CaseState.
    if "ticket_id" in legacy:
        legacy = {**legacy, "case_id": legacy["ticket_id"]}
    required = ("case_id", "bundle", "customer", "order_facts", "payment", "delivery")
    missing = [key for key in required if key not in legacy]
    if missing:
        raise ValueError(f"PolicyAgent state is missing keys: {', '.join(missing)}")
    return {key: legacy[key] for key in required}


def _call_llm(llm: Any, prompt: str) -> Any:
    """Support callable, LangChain-style and project-client LLM adapters."""
    if hasattr(llm, "invoke"):
        return llm.invoke(prompt)
    if hasattr(llm, "complete"):
        return llm.complete(prompt)
    if callable(llm):
        return llm(prompt)
    raise TypeError("LLM client must be callable or expose invoke()/complete()")


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "dict"):
        return value.dict()
    return vars(value)


def _parse_response(response: Any) -> dict[str, Any]:
    if isinstance(response, dict):
        return response
    if hasattr(response, "content"):
        response = response.content
    if hasattr(response, "text"):
        response = response.text
    try:
        parsed = json.loads(str(response))
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _to_decision_contract(result: DecisionResult) -> Any:
    """Use the frozen shared contract when M1 has added it."""
    try:
        from src.contracts import PolicyDecision  # type: ignore
    except ImportError:
        return result
    return PolicyDecision(**result.model_dump())


def _to_handoff_contract(data: dict[str, Any]) -> Any:
    """Return the shared Handoff model when the frozen contract is present."""
    try:
        from src.contracts import Handoff  # type: ignore
    except ImportError:
        return data
    return Handoff(**data)
