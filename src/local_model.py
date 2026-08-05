"""Optional local-only Ollama adapter for post-verification explanations."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .config import (
    LOCAL_MODEL_TIMEOUT_SECONDS,
    MODEL_NAME,
    MODEL_PARAMETER_SIZE_BILLION,
    OLLAMA_BASE_URL,
    USE_LOCAL_LLM,
)


class LocalModelClient(Protocol):
    model_name: str
    parameter_count_billion: float

    def generate(self, prompt: str) -> str:
        """Generate text using a local runtime only."""


def validate_local_model(client: LocalModelClient) -> None:
    if not client.model_name.strip():
        raise ValueError("Local model name must be declared")
    if client.parameter_count_billion < 0:
        raise ValueError("Model parameter count cannot be negative")
    if client.parameter_count_billion > 10:
        raise ValueError("Model exceeds the 10B parameter limit")


@dataclass
class OllamaLocalModelClient:
    model_name: str = MODEL_NAME
    parameter_count_billion: float = MODEL_PARAMETER_SIZE_BILLION
    base_url: str = OLLAMA_BASE_URL
    timeout_seconds: float = LOCAL_MODEL_TIMEOUT_SECONDS
    _disabled_reason: str | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        validate_local_model(self)
        parsed = urlparse(self.base_url)
        if parsed.scheme != "http" or parsed.hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise ValueError("Ollama endpoint must use HTTP on localhost")
        if self.timeout_seconds <= 0:
            raise ValueError("Local model timeout must be positive")

    def generate(self, prompt: str) -> str:
        if self._disabled_reason is not None:
            raise RuntimeError(self._disabled_reason)
        payload = json.dumps(
            {
                "model": self.model_name,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0},
            }
        ).encode("utf-8")
        request = Request(
            f"{self.base_url.rstrip('/')}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            self._disabled_reason = f"Ollama unavailable: {type(exc).__name__}"
            raise RuntimeError(self._disabled_reason) from exc
        text = body.get("response")
        if not isinstance(text, str):
            raise RuntimeError("Ollama response does not contain generated text")
        return text.strip()


def build_local_model_client() -> LocalModelClient | None:
    return OllamaLocalModelClient() if USE_LOCAL_LLM else None
