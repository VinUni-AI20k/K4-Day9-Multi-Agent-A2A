import time
from abc import ABC, abstractmethod
from typing import Tuple, Dict, Any
from src.contracts import CaseState, Handoff
from src.trace import tracer

class BaseAgent(ABC):
    def __init__(self, agent_name: str):
        self.agent_name = agent_name

    @abstractmethod
    def process(self, state: CaseState) -> Tuple[Dict[str, Any], list[str], list[str], str]:
        """
        Implementation per agent.
        Returns: (facts_dict, evidence_ids, missing_or_conflicting, next_suggestion)
        """
        pass

    def run(self, state: CaseState, question: str = "Analyze domain facts") -> Tuple[Dict[str, Any], Handoff]:
        case_id = state.get("case_id", "unknown_case")
        
        # Emit start event
        tracer.emit("agent_start", case_id=case_id, agent=self.agent_name, question=question)
        start_time = time.time()

        try:
            facts, evidence_ids, missing_conflicting, next_suggestion = self.process(state)
        except Exception as e:
            # Fallback handling on error
            facts = {}
            evidence_ids = []
            missing_conflicting = [f"ERROR: {str(e)}"]
            next_suggestion = "Agent processing failed, fallback to empty facts"

        elapsed_ms = int((time.time() - start_time) * 1000)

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

        # Emit end and handoff events
        tracer.emit("agent_end", case_id=case_id, agent=self.agent_name, latency_ms=elapsed_ms)
        tracer.emit("handoff", case_id=case_id, from_agent=self.agent_name, to_agent="policy_agent", handoff=handoff.model_dump())

        return facts, handoff
