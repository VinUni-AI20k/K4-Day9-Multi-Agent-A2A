import json
import os
import time
from typing import Any, Dict, Optional, Tuple

from src.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MAX_TOKENS,
    LLM_MODEL,
    LLM_SEED,
    LLM_TEMPERATURE,
    LLM_TIMEOUT_SECONDS,
)

class LLMClient:
    def __init__(self):
        self.model = LLM_MODEL
        self.temperature = LLM_TEMPERATURE
        self.seed = LLM_SEED
        self.max_tokens = LLM_MAX_TOKENS
        self.timeout_seconds = LLM_TIMEOUT_SECONDS
        self.api_key = LLM_API_KEY or os.getenv("OPENAI_API_KEY", "")
        self.base_url = LLM_BASE_URL or os.getenv("OPENAI_BASE_URL", None)
        self._client = None

    def _get_client(self):
        if self._client is None:
            if not self.api_key or not self.base_url:
                return None
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=self.api_key, base_url=self.base_url)
            except Exception:
                self._client = None
        return self._client

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_retries: int = 3,
        fallback_response: Optional[Dict[str, Any]] = None
    ) -> Tuple[Dict[str, Any], int, int, int]:
        """
        Generate JSON response using OpenAI API with exponential backoff retry.
        Returns: (parsed_json_dict, latency_ms, tokens_in, tokens_out)
        """
        client = self._get_client()
        start_time = time.perf_counter()

        if client is None or not self.api_key or not self.base_url:
            # Mock / Fallback response for offline or testing environment
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return fallback_response or {}, elapsed_ms, 0, 0

        delay = 1.0
        for attempt in range(max_retries):
            try:
                t0 = time.perf_counter()
                response = client.chat.completions.create(
                    model=self.model,
                    temperature=self.temperature,
                    seed=self.seed,
                    max_tokens=self.max_tokens,
                    timeout=self.timeout_seconds,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ]
                )
                t1 = time.perf_counter()
                latency_ms = int((t1 - t0) * 1000)
                
                content = response.choices[0].message.content or "{}"
                parsed_json = json.loads(content)
                if not isinstance(parsed_json, dict):
                    raise ValueError("LLM JSON response must be an object")
                
                tokens_in = response.usage.prompt_tokens if response.usage else 0
                tokens_out = response.usage.completion_tokens if response.usage else 0

                return parsed_json, latency_ms, tokens_in, tokens_out
            except Exception:
                if attempt == max_retries - 1:
                    latency_ms = int((time.perf_counter() - start_time) * 1000)
                    return fallback_response or {}, latency_ms, 0, 0
                time.sleep(delay)
                delay *= 2.0

        latency_ms = int((time.perf_counter() - start_time) * 1000)
        return fallback_response or {}, latency_ms, 0, 0

llm_client = LLMClient()
