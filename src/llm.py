"""Hugging Face Inference Providers adapter for Qwen."""
from __future__ import annotations
import json
import os
from typing import Any
from .config import HF_MODEL, HF_PROVIDER, LLM_MAX_TOKENS, LLM_SEED, LLM_TEMPERATURE

class QwenHuggingFaceClient:
    """Expose ``invoke(prompt)`` so PolicyAgent remains provider-agnostic."""
    def __init__(self, token: str | None = None) -> None:
        token = token or os.getenv("HF_TOKEN")
        if not token:
            raise ValueError("HF_TOKEN is required to enable Hugging Face Qwen inference")
        try:
            from huggingface_hub import InferenceClient
        except ImportError as exc:
            raise RuntimeError("Install huggingface_hub to enable the Qwen provider") from exc
        self.client = InferenceClient(api_key=token, provider=HF_PROVIDER, timeout=60)

    def invoke(self, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model=HF_MODEL,
            messages=[
                {"role": "system", "content": "Return valid JSON only. Follow the requested schema exactly."},
                {"role": "user", "content": prompt},
            ],
            temperature=LLM_TEMPERATURE,
            max_tokens=LLM_MAX_TOKENS,
            seed=LLM_SEED,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("Hugging Face Qwen returned an empty response")
        return content

def create_llm() -> QwenHuggingFaceClient | None:
    """Return None when no token is configured, preserving offline operation."""
    return QwenHuggingFaceClient() if os.getenv("HF_TOKEN") else None
