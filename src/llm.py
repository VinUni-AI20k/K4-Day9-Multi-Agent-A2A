import time
import json
import os
from typing import Dict, Any, Tuple, Optional
from src.config import LLM_MODEL, LLM_TEMPERATURE, LLM_SEED, LLM_API_KEY, LLM_BASE_URL

class LLMClient:
    def __init__(self):
        self.model = LLM_MODEL
        self.temperature = LLM_TEMPERATURE
        self.seed = LLM_SEED
        self.api_key = LLM_API_KEY or os.getenv("OPENAI_API_KEY", "")
        self.base_url = LLM_BASE_URL or os.getenv("OPENAI_BASE_URL", None)
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                from openai import OpenAI
                if self.base_url:
                    self._client = OpenAI(api_key=self.api_key or "dummy", base_url=self.base_url)
                else:
                    self._client = OpenAI(api_key=self.api_key or "dummy")
            except Exception as e:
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
        start_time = time.time()

        if client is None or not self.api_key or self.api_key == "dummy":
            # Mock / Fallback response for offline or testing environment
            elapsed_ms = int((time.time() - start_time) * 1000)
            return fallback_response or {}, elapsed_ms, 0, 0

        delay = 1.0
        for attempt in range(max_retries):
            try:
                t0 = time.time()
                response = client.chat.completions.create(
                    model=self.model,
                    temperature=self.temperature,
                    seed=self.seed,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ]
                )
                t1 = time.time()
                latency_ms = int((t1 - t0) * 1000)
                
                content = response.choices[0].message.content or "{}"
                parsed_json = json.loads(content)
                
                tokens_in = response.usage.prompt_tokens if response.usage else 0
                tokens_out = response.usage.completion_tokens if response.usage else 0

                return parsed_json, latency_ms, tokens_in, tokens_out
            except Exception as e:
                if attempt == max_retries - 1:
                    latency_ms = int((time.time() - start_time) * 1000)
                    return fallback_response or {}, latency_ms, 0, 0
                time.sleep(delay)
                delay *= 2.0

        latency_ms = int((time.time() - start_time) * 1000)
        return fallback_response or {}, latency_ms, 0, 0

llm_client = LLMClient()
