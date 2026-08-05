import time
import threading
from abc import ABC, abstractmethod
from queue import Empty, Queue
from typing import Any, Dict, Tuple

from src.config import AGENT_TIMEOUT_SECONDS
from src.contracts import CaseState, Handoff
from src.trace import tracer

class BaseAgent(ABC):
    def __init__(
        self, agent_name: str, timeout_seconds: float = AGENT_TIMEOUT_SECONDS
    ):
        self.agent_name = agent_name
        self.timeout_seconds = timeout_seconds

    @abstractmethod
    def process(self, state: CaseState) -> Tuple[Dict[str, Any], list[str], list[str], str]:
        """
        Implementation per agent.
        Returns: (facts_dict, evidence_ids, missing_or_conflicting, next_suggestion)
        """
        pass

    def run(self, state: CaseState, question: str = "Analyze domain facts") -> Tuple[Dict[str, Any], Handoff]:
        case_id = state.get("case_id", "EC_000")
        
        tracer.emit(
            "agent_start",
            case_id=case_id,
            from_agent=self.agent_name,
            question=question,
        )
        start_time = time.perf_counter()

        try:
            facts, evidence_ids, missing_conflicting, next_suggestion = (
                self._process_with_timeout(state)
            )
        except Exception as exc:
            tracer.emit(
                "error",
                case_id=case_id,
                from_agent=self.agent_name,
                error=str(exc),
            )
            raise

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        # Build Handoff envelope
        handoff = Handoff(
            ticket_id=case_id,
            from_agent=self.agent_name,
            to_agent="policy_agent",
            question=question,
            facts=facts,
            evidence_ids=evidence_ids,
            missing_or_conflicting=missing_conflicting,
            next_suggestion=next_suggestion
        )

        tracer.emit(
            "agent_end",
            case_id=case_id,
            from_agent=self.agent_name,
            latency_ms=elapsed_ms,
        )
        tracer.emit(
            "handoff",
            case_id=case_id,
            from_agent=self.agent_name,
            to_agent="policy_agent",
            question=handoff.question,
            facts=handoff.facts.model_dump(),
            evidence_ids=handoff.evidence_ids,
            missing_or_conflicting=handoff.missing_or_conflicting,
            next_suggestion=handoff.next_suggestion,
            latency_ms=elapsed_ms,
        )

        return facts, handoff

    def _process_with_timeout(
        self, state: CaseState
    ) -> Tuple[Dict[str, Any], list[str], list[str], str]:
        """Run domain work behind a best-effort deadline.

        Python cannot forcibly stop a running thread; a timed-out daemon may
        finish in the background, but it can no longer block the graph worker.
        """
        result_queue: Queue[tuple[bool, Any]] = Queue(maxsize=1)

        def invoke() -> None:
            try:
                result_queue.put((True, self.process(state)))
            except BaseException as exc:
                result_queue.put((False, exc))

        worker = threading.Thread(target=invoke, daemon=True)
        worker.start()
        try:
            succeeded, result = result_queue.get(timeout=self.timeout_seconds)
        except Empty as exc:
            raise TimeoutError(
                f"{self.agent_name} exceeded {self.timeout_seconds:g}s timeout"
            ) from exc
        if not succeeded:
            raise result
        return result
