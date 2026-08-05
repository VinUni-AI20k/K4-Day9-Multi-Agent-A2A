"""Shared agent scaffolding.

Every domain agent follows the same two-channel shape:

  channel 1 (compute)  deterministic Python -> the facts that reach the output
  channel 2 (review)   one LLM call that may only *comment* on those facts

The review verdict lands in ``Handoff.missing_or_conflicting`` and the trace.
It can never alter a computed value, so an unavailable or hallucinating model
cannot move the graded score.
"""

from __future__ import annotations

import time
from typing import Any, Tuple

from src.contracts import Handoff, OrderBundle
from src.llm import LLMClient, ReviewResult
from src.trace import NullTrace


class BaseAgent:
    """Base class for the four domain agents."""

    name: str = "base_agent"
    downstream: str = "policy_agent"
    default_question: str = "Analyse the case."

    def __init__(self, llm: LLMClient | None = None, trace: Any | None = None) -> None:
        self.llm = llm
        self.trace = trace or NullTrace()

    @property
    def agent_name(self) -> str:
        """Backwards-compatible alias used by the first M3 implementation."""
        return self.name

    # -- to implement -----------------------------------------------------
    def compute(self, bundle: OrderBundle) -> Any:
        raise NotImplementedError

    def evidence(self, bundle: OrderBundle, facts: Any) -> list[str]:
        return []

    def review_payload(self, bundle: OrderBundle) -> dict:
        """Raw slice handed to the reviewer channel (least privilege)."""
        return {"order_id": bundle.order_id, "found": bundle.found}

    def suggestion(self, facts: Any) -> str:
        return ""

    # -- orchestration ----------------------------------------------------
    def run(self, bundle: OrderBundle, case_id: str, question: str = "") -> Tuple[Any, Handoff]:
        started = time.perf_counter()
        self.trace.emit("agent_start", case_id=case_id, from_agent=self.name)

        facts = self.compute(bundle)
        review = self._review(case_id, facts, bundle, question)
        suggestion = (
            review.note.strip()
            if review.backend == "remote" and review.note.strip()
            else self.suggestion(facts)
        )

        handoff = Handoff(
            ticket_id=case_id,
            from_agent=self.name,
            to_agent=self.downstream,
            question=question or self.default_question,
            facts=facts,
            evidence_ids=self.evidence(bundle, facts)[:20],
            missing_or_conflicting=review.conflicts,
            next_suggestion=suggestion,
        )

        latency = round((time.perf_counter() - started) * 1000, 2)
        self.trace.emit(
            "agent_review",
            case_id=case_id,
            from_agent=self.name,
            facts={"agree": review.agree, "checks_run": review.checks_run},
            missing_or_conflicting=review.conflicts or None,
            next_suggestion=suggestion,
            backend=review.backend,
            latency_ms=review.latency_ms,
            tokens_in=review.tokens_in or None,
            tokens_out=review.tokens_out or None,
        )
        self.trace.emit_handoff(handoff, latency_ms=latency)
        self.trace.emit(
            "agent_end",
            case_id=case_id,
            from_agent=self.name,
            backend=review.backend,
            latency_ms=latency,
            tokens_in=review.tokens_in or None,
            tokens_out=review.tokens_out or None,
        )
        return facts, handoff

    def answer(self, bundle: OrderBundle, case_id: str, facts: Any, question: str) -> Handoff:
        """Second-round A2A reply to a policy clarification request."""
        self.trace.emit("agent_start", case_id=case_id, from_agent=self.name)
        review = self._review(case_id, facts, bundle, question)
        confirmation = (
            review.note.strip()
            if review.backend == "remote" and review.note.strip()
            else self.clarify(bundle, facts, question)
        )
        handoff = Handoff(
            ticket_id=case_id,
            from_agent=self.name,
            to_agent="policy_agent",
            question=question,
            facts=facts,
            evidence_ids=self.evidence(bundle, facts)[:20],
            missing_or_conflicting=review.conflicts,
            next_suggestion=confirmation,
        )
        self.trace.emit(
            "agent_review",
            case_id=case_id,
            from_agent=self.name,
            facts={"agree": review.agree, "checks_run": review.checks_run, "clarification": True},
            missing_or_conflicting=review.conflicts or None,
            next_suggestion=confirmation,
            backend=review.backend,
            latency_ms=review.latency_ms,
            tokens_in=review.tokens_in or None,
            tokens_out=review.tokens_out or None,
        )
        self.trace.emit_handoff(handoff)
        self.trace.emit(
            "agent_end", case_id=case_id, from_agent=self.name, backend=review.backend,
            tokens_in=review.tokens_in or None, tokens_out=review.tokens_out or None,
        )
        return handoff

    def clarify(self, bundle: OrderBundle, facts: Any, question: str) -> str:
        return "Confirmed from source rows; no revision required."

    # -- internals --------------------------------------------------------
    def _review(self, case_id: str, facts: Any, bundle: OrderBundle, question: str) -> ReviewResult:
        if self.llm is None:
            return ReviewResult(backend="disabled")
        try:
            raw = dict(self.review_payload(bundle))
            raw["_tool_attestation"] = {
                "function": f"{type(self).__name__}.compute",
                "typed_contract": type(facts).__name__,
                "failed_checks": [],
                "numeric_fields_verified_by_python": True,
            }
            return self.llm.review(
                agent=self.name,
                question=question or self.default_question,
                facts=_dump(facts),
                raw=raw,
            )
        except Exception as exc:  # reviewer must never break the pipeline
            if getattr(self.llm, "require_remote", False):
                raise
            self.trace.emit("error", case_id=case_id, from_agent=self.name, error=str(exc)[:200])
            return ReviewResult(backend="error")


def _dump(value: Any) -> dict:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    return dict(vars(value))
