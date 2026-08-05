from __future__ import annotations

import pytest

from dispute_resolution.model import OpenAIStructuredModelRunner
from dispute_resolution.schemas.handoffs import AgentCommentary


class FakeStructuredRunnable:
    def __init__(self, owner) -> None:
        self.owner = owner

    async def ainvoke(self, messages):
        self.owner.calls += 1
        if self.owner.calls < 3:
            return {"parsed": None, "raw": None, "parsing_error": ValueError("bad json")}
        return {
            "parsed": AgentCommentary(
                rationale_summary="Verified facts.", warnings=[]
            ),
            "raw": None,
            "parsing_error": None,
        }


class FakeChatModel:
    def __init__(self) -> None:
        self.calls = 0

    def with_structured_output(self, schema, *, method, include_raw):
        assert schema is AgentCommentary
        assert method == "json_schema"
        assert include_raw is True
        return FakeStructuredRunnable(self)


@pytest.mark.asyncio
async def test_structured_parse_is_retried_at_most_twice():
    model = FakeChatModel()
    result = await OpenAIStructuredModelRunner(model).ainvoke(
        AgentCommentary,
        system_prompt="test agent",
        facts={"verified": True},
    )
    assert result.parsed.rationale_summary == "Verified facts."
    assert model.calls == 3
