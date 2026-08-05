"""Single hardcoded OpenAI model factory and structured-output runner."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from dispute_resolution.config import (
    MODEL_MAX_RETRIES,
    MODEL_NAME,
    MODEL_TEMPERATURE,
)
from dispute_resolution.schemas.handoffs import ModelUsage

ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class StructuredInvocation(Generic[ModelT]):
    parsed: ModelT
    usage: ModelUsage


class ModelRunner(Protocol):
    async def ainvoke(
        self,
        schema: type[ModelT],
        *,
        system_prompt: str,
        facts: BaseModel | dict[str, Any],
    ) -> StructuredInvocation[ModelT]: ...


class OpenAIStructuredModelRunner:
    """Calls the approved snapshot and never requests hidden chain-of-thought."""

    def __init__(self, model: ChatOpenAI) -> None:
        self._model = model

    async def ainvoke(
        self,
        schema: type[ModelT],
        *,
        system_prompt: str,
        facts: BaseModel | dict[str, Any],
    ) -> StructuredInvocation[ModelT]:
        payload = facts.model_dump(mode="json") if isinstance(facts, BaseModel) else facts
        started = time.perf_counter()
        messages = [
            ("system", system_prompt),
            (
                "human",
                "Analyze only the verified facts below. Return the requested "
                "structured object and a concise rationale summary. Do not "
                "invent events or expose hidden chain-of-thought.\n\n"
                + json.dumps(payload, ensure_ascii=False),
            ),
        ]
        result: dict[str, Any] | None = None
        parsing_error: Exception | None = None
        for attempt in range(MODEL_MAX_RETRIES + 1):
            structured = self._model.with_structured_output(
                schema, method="json_schema", include_raw=True
            )
            result = await structured.ainvoke(messages)
            parsing_error = result.get("parsing_error")
            parsed = result.get("parsed")
            if parsing_error is None and isinstance(parsed, schema):
                break
            if attempt == MODEL_MAX_RETRIES:
                if parsing_error is not None:
                    raise ValueError(
                        f"Structured output parsing failed: {parsing_error}"
                    ) from parsing_error
                raise TypeError(f"Model did not return {schema.__name__}")

        if result is None:
            raise RuntimeError("Structured model runner completed without a response")
        latency_ms = (time.perf_counter() - started) * 1000
        parsed = result.get("parsed")
        if not isinstance(parsed, schema):
            raise TypeError(f"Model did not return {schema.__name__}")
        return StructuredInvocation(
            parsed=parsed,
            usage=_extract_usage(result.get("raw"), latency_ms),
        )


def _extract_usage(raw: Any, latency_ms: float) -> ModelUsage:
    usage = getattr(raw, "usage_metadata", None) or {}
    response_metadata = getattr(raw, "response_metadata", None) or {}
    token_usage = response_metadata.get("token_usage", {})
    input_tokens = usage.get("input_tokens", token_usage.get("prompt_tokens"))
    output_tokens = usage.get("output_tokens", token_usage.get("completion_tokens"))
    total_tokens = usage.get("total_tokens", token_usage.get("total_tokens"))
    return ModelUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        latency_ms=round(latency_ms, 2),
    )


def build_model_runner() -> OpenAIStructuredModelRunner:
    """Load only the API key from .env; model identity remains hardcoded."""

    load_dotenv()
    model = ChatOpenAI(
        model=MODEL_NAME,
        temperature=MODEL_TEMPERATURE,
        max_retries=MODEL_MAX_RETRIES,
    )
    return OpenAIStructuredModelRunner(model)
