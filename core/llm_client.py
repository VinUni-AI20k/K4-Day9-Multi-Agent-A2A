"""
core/llm_client.py  (with retry + backoff)
-------------------------------------------
Thin, reliable wrapper around Groq API.
Model: llama-3.1-8b-instant  (8 B parameters ≤ 10 B limit)
Model name is HARDCODED here (not in .env) per contest rules.
Retry: exponential backoff on 429 (rate limit) up to 4 attempts.
"""
from __future__ import annotations
import json, re, os, time
import requests
from dotenv import load_dotenv

load_dotenv()

# ── Hardcoded model (required by contest) ─────────────────────────
LLM_MODEL     = "llama-3.1-8b-instant"
LLM_PROVIDER  = "groq"
GROQ_API_URL  = "https://api.groq.com/openai/v1/chat/completions"

# Retry settings for 429 rate limiting
MAX_RETRIES    = 4
BASE_WAIT_SEC  = 5    # start with 5s, then 10s, 20s, 40s


class LLMClient:
    def __init__(self):
        self.api_key = os.getenv("GROQ_API_KEY", "")
        self.model   = LLM_MODEL

    def chat(self, system: str, user: str,
             max_tokens: int = 800, temperature: float = 0.1) -> str:
        """
        Call Groq with exponential backoff retry on 429 rate limit.
        Returns raw text. Raises on unrecoverable error.
        """
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY missing – add it to .env")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": user},
            ],
            "temperature": temperature,
            "max_tokens":  max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type":  "application/json",
        }

        last_exc = None
        for attempt in range(MAX_RETRIES):
            try:
                resp = requests.post(GROQ_API_URL, json=payload,
                                     headers=headers, timeout=60)
                if resp.status_code == 429:
                    # Check Retry-After header first
                    retry_after = resp.headers.get("Retry-After")
                    if retry_after:
                        wait = float(retry_after) + 1
                    else:
                        wait = BASE_WAIT_SEC * (2 ** attempt)
                    print(f"      [rate-limit] 429 – waiting {wait:.0f}s (attempt {attempt+1}/{MAX_RETRIES})")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"].strip()
            except requests.exceptions.HTTPError as e:
                if "429" in str(e):
                    wait = BASE_WAIT_SEC * (2 ** attempt)
                    print(f"      [rate-limit] 429 – waiting {wait:.0f}s (attempt {attempt+1}/{MAX_RETRIES})")
                    time.sleep(wait)
                    last_exc = e
                else:
                    raise
            except Exception as e:
                last_exc = e
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2)

        raise RuntimeError(f"LLM failed after {MAX_RETRIES} retries: {last_exc}")

    def chat_json(self, system: str, user: str,
                  max_tokens: int = 800, temperature: float = 0.0) -> dict:
        """Like chat() but extracts and parses first JSON object."""
        raw = self.chat(system, user, max_tokens, temperature)
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group())
            except json.JSONDecodeError:
                pass
        return {}


_client: LLMClient | None = None

def get_client() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
