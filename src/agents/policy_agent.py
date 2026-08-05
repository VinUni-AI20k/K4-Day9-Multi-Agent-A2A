"""Agent wrapper around the pure EC_POLICY_V2 decision table."""

from __future__ import annotations

from typing import Any

from ..policies.ec_policy_v2 import ECPolicyV2
from ..schemas import AgentMessage, PolicyAgentResult


class PolicyAgent:
    name = "policy_agent"

    def decide(self, case_id: str, facts: dict[str, Any]) -> AgentMessage:
        result = PolicyAgentResult.model_validate(ECPolicyV2.evaluate(facts))
        return AgentMessage(
            case_id=case_id,
            sender=self.name,
            recipient="output_builder",
            kind="policy_decision",
            payload=result.model_dump(mode="python"),
        )
