"""LLM client used strictly as a reviewer, never as a calculator.

Design rule for this lab: every number that reaches output/EC_XXX.json is
produced by deterministic Python.  The model is asked one structured question
per agent -- "do the computed facts agree with the raw evidence?" -- and its
    answer only ever lands in Handoff.missing_or_conflicting and the trace. A
    malfunctioning model therefore cannot change a single graded value.

Two backends:
  * RemoteBackend  - OpenAI-compatible chat completions (JSON mode).
  * OfflineBackend - deterministic rule-based reviewer used when no API key is
    configured, so the pipeline stays runnable and reproducible offline.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from src.config import (
    ENABLE_LLM_REVIEW,
    LLM_MAX_RETRIES,
    LLM_TIMEOUT_S,
    MAX_TOKENS,
    MODEL_BASE_URL,
    MODEL_NAME,
    PROMPT_DIR,
    REQUIRE_REMOTE_LLM,
    SEED,
    TEMPERATURE,
    api_key,
)


BREAKER_THRESHOLD = 3


@dataclass
class ReviewResult:
    """Structured verdict returned by the reviewer channel."""

    agree: bool = True
    conflicts: list[str] = field(default_factory=list)
    note: str = ""
    latency_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    backend: str = "offline"
    checks_run: list[str] = field(default_factory=list)


@dataclass
class DispatchResult:
    """Coordinator-generated specialist questions plus runtime provenance."""

    questions: dict[str, str] = field(default_factory=dict)
    latency_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    backend: str = "offline"


@dataclass
class AgentTurnResult:
    """Generic structured turn used by planner, controller and policy agents."""

    data: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    backend: str = "offline"


class LLMClient:
    """Dispatches to a remote model when configured, offline heuristics if not."""

    def __init__(self, enabled: bool | None = None, require_remote: bool | None = None) -> None:
        self.enabled = ENABLE_LLM_REVIEW if enabled is None else enabled
        self.require_remote = REQUIRE_REMOTE_LLM if require_remote is None else require_remote
        self.api_key = api_key()
        self.base_url = MODEL_BASE_URL.rstrip("/")
        self.remote = bool(self.api_key and self.base_url)
        self.backend = "remote" if self.remote else "offline"
        self.model = MODEL_NAME
        # Surfaced so a silent fall back to the offline reviewer is visible
        # instead of looking like a successful remote run.
        self.last_error: str | None = None
        self.remote_calls = 0
        self.fallback_calls = 0
        # Circuit breaker: a run makes ~350 reviewer calls. If the endpoint is
        # unreachable or the key is rejected, retrying every single one costs
        # minutes and changes nothing, so trip open after a few failures and
        # serve the offline reviewer for the rest of the run.
        self._consecutive_failures = 0
        self._breaker_open = False
        if self.enabled and self.require_remote and not self.remote:
            raise RuntimeError(
                "EC_REQUIRE_REMOTE_LLM=1 but no remote LLM credentials/base URL are available"
            )

    # -- public API -------------------------------------------------------
    def review(self, agent: str, question: str, facts: dict, raw: dict) -> ReviewResult:
        """Ask the reviewer whether `facts` are consistent with `raw`."""
        if not self.enabled:
            return ReviewResult(backend="disabled")
        started = time.perf_counter()
        if self.remote and not self._breaker_open:
            result = self._review_remote(agent, question, facts, raw)
            if result is not None:
                self.remote_calls += 1
                self._consecutive_failures = 0
                result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
                return result
            self._consecutive_failures += 1
            if self._consecutive_failures >= BREAKER_THRESHOLD:
                self._breaker_open = True
        if self.remote:
            self.fallback_calls += 1
        if self.require_remote:
            raise RuntimeError(f"remote reviewer failed for {agent}: {self.last_error or 'invalid response'}")
        result = offline_review(agent, facts, raw)
        result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return result

    def dispatch(self, ticket: dict, datastore_summary: dict) -> DispatchResult:
        """Ask the coordinator model to route a ticket using its capability map."""
        if not self.enabled:
            return DispatchResult(backend="disabled")
        started = time.perf_counter()
        if self.remote and not self._breaker_open:
            result = self._dispatch_remote(ticket, datastore_summary)
            if result is not None:
                required = {
                    "customer_agent", "order_product_agent", "payment_agent", "delivery_agent"
                }
                if self.require_remote and set(result.questions) != required:
                    raise RuntimeError("remote coordinator returned an invalid or incomplete dispatch")
                self.remote_calls += 1
                self._consecutive_failures = 0
                result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
                return result
            self._consecutive_failures += 1
            if self._consecutive_failures >= BREAKER_THRESHOLD:
                self._breaker_open = True
        if self.remote:
            self.fallback_calls += 1
        if self.require_remote:
            raise RuntimeError(f"remote coordinator failed: {self.last_error or 'invalid response'}")
        return DispatchResult(
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            backend="offline",
        )

    def complete_json(self, agent: str, payload: dict) -> AgentTurnResult:
        """Run one strict structured agent turn using that agent's own prompt."""
        if not self.enabled:
            raise RuntimeError(f"structured agent turn {agent} requires LLM review to be enabled")
        started = time.perf_counter()
        if self.remote and not self._breaker_open:
            user_prompt = json.dumps(payload, ensure_ascii=False, default=str)
            response = self._request_remote(_system_prompt_for(agent), user_prompt)
            if response is not None:
                parsed, usage = response
                self.remote_calls += 1
                self._consecutive_failures = 0
                return AgentTurnResult(
                    data=parsed,
                    latency_ms=round((time.perf_counter() - started) * 1000, 2),
                    tokens_in=int(usage.get("prompt_tokens", 0) or 0),
                    tokens_out=int(usage.get("completion_tokens", 0) or 0),
                    backend="remote",
                )
            self._consecutive_failures += 1
            if self._consecutive_failures >= BREAKER_THRESHOLD:
                self._breaker_open = True
        if self.remote:
            self.fallback_calls += 1
        if self.require_remote:
            raise RuntimeError(
                f"remote structured agent {agent} failed: {self.last_error or 'invalid response'}"
            )
        raise RuntimeError(f"structured agent {agent} has no remote backend")

    # -- remote -----------------------------------------------------------
    @property
    def breaker_open(self) -> bool:
        return self._breaker_open

    def _review_remote(self, agent: str, question: str, facts: dict, raw: dict) -> ReviewResult | None:
        prompt = _build_prompt(agent, question, facts, raw)
        response = self._request_remote(_system_prompt_for(agent), prompt)
        if response is None:
            return None
        parsed, usage = response
        return ReviewResult(
            agree=bool(parsed.get("agree", True)),
            conflicts=[str(c) for c in parsed.get("conflicts", []) if str(c).strip()],
            note=str(parsed.get("note", parsed.get("rationale", "")))[:500],
            checks_run=[str(c) for c in parsed.get("checks_run", []) if str(c).strip()][:20],
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            backend="remote",
        )

    def _dispatch_remote(self, ticket: dict, datastore_summary: dict) -> DispatchResult | None:
        prompt = json.dumps(
            {"ticket": ticket, "datastore_summary": datastore_summary},
            ensure_ascii=False,
            default=str,
        )
        response = self._request_remote(_system_prompt_for("coordinator_agent"), prompt)
        if response is None:
            return None
        parsed, usage = response
        allowed = (
            "customer_agent",
            "order_product_agent",
            "payment_agent",
            "delivery_agent",
        )
        questions = {}
        for name in allowed:
            value = parsed.get(name)
            if isinstance(value, str) and _valid_dispatch_question(value):
                questions[name] = value.strip()[:1000]
        return DispatchResult(
            questions=questions,
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            backend="remote",
        )

    def _request_remote(self, system_prompt: str, user_prompt: str) -> tuple[dict, dict] | None:
        payload = {
            "model": self.model,
            "temperature": TEMPERATURE,
            "seed": SEED,
            "max_tokens": MAX_TOKENS,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        for attempt in range(LLM_MAX_RETRIES):
            try:
                with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_S) as response:
                    data = json.loads(response.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
                parsed = _safe_json(content)
                usage = data.get("usage") or {}
                return parsed, usage
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200] if hasattr(exc, "read") else ""
                self.last_error = f"HTTP {exc.code}: {detail}"
                # 4xx other than rate limiting will not fix themselves.
                if exc.code != 429 and 400 <= exc.code < 500:
                    return None
                if attempt == LLM_MAX_RETRIES - 1:
                    return None
                time.sleep(2**attempt)
            except (urllib.error.URLError, KeyError, ValueError, TimeoutError) as exc:
                self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
                if attempt == LLM_MAX_RETRIES - 1:
                    return None
                time.sleep(2**attempt)
        return None


_REVIEW_ENVELOPE = (
    "You audit an e-commerce dispute pipeline. You are given raw order evidence and "
    "facts computed by deterministic domain tools. Follow the specialist instructions "
    "step by step. Review the supplied values; never invent or mentally recompute numbers. "
    'Reply with JSON containing "agree", "conflicts", "note", and "checks_run". '
    "Each conflict must cite a concrete field name. Return an empty list when consistent."
)


_PROMPT_FILE_BY_AGENT = {
    "coordinator_agent": "coordinator.md",
    "customer_agent": "customer.md",
    "order_product_agent": "order_product.md",
    "payment_agent": "payment.md",
    "delivery_agent": "delivery.md",
    "policy_agent": "policy.md",
    "verifier_agent": "verifier.md",
    "planner_agent": "planner.md",
    "controller_agent": "controller.md",
    "agentic_policy_agent": "agentic_policy.md",
    "classification_agent": "classification.md",
    "agentic_verifier_agent": "agentic_verifier.md",
    "verifier_arbiter_agent": "verifier_arbiter.md",
}


@lru_cache(maxsize=16)
def _system_prompt_for(agent: str) -> str:
    """Compose shared evidence rules with the selected specialist contract."""
    shared_path = PROMPT_DIR / "shared_context.md"
    shared = shared_path.read_text(encoding="utf-8") if shared_path.exists() else ""
    filename = _PROMPT_FILE_BY_AGENT.get(agent)
    specialist_path = PROMPT_DIR / filename if filename else None
    specialist = (
        specialist_path.read_text(encoding="utf-8")
        if specialist_path is not None and specialist_path.exists()
        else ""
    )
    if agent == "coordinator_agent":
        return specialist
    if agent in {
        "planner_agent", "controller_agent", "agentic_policy_agent", "classification_agent",
        "agentic_verifier_agent", "verifier_arbiter_agent"
    }:
        return "\n\n".join(part for part in (shared, specialist) if part)
    return "\n\n".join(part for part in (shared, specialist, _REVIEW_ENVELOPE) if part)


def _valid_dispatch_question(value: str) -> bool:
    """Reject model answers masquerading as coordinator dispatch questions."""
    text = value.strip()
    if len(text) < 20 or not text.endswith("?"):
        return False
    if any(mark in text for mark in ("{", "}", "[", "]", '"')):
        return False
    forbidden = ("customer_unique_id=", "payment_total_brl=", "true", "false")
    return not any(token in text.lower() for token in forbidden)


def _build_prompt(agent: str, question: str, facts: dict, raw: dict) -> str:
    return json.dumps(
        {"agent": agent, "question": question, "raw_evidence": raw, "computed_facts": facts},
        ensure_ascii=False,
        default=str,
    )


def _safe_json(text: Any) -> dict:
    try:
        parsed = json.loads(str(text))
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        start, end = str(text).find("{"), str(text).rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(str(text)[start : end + 1])
                return parsed if isinstance(parsed, dict) else {}
            except ValueError:
                return {}
        return {}


# ---------------------------------------------------------------------------
# Offline reviewer
# ---------------------------------------------------------------------------


def offline_review(agent: str, facts: dict, raw: dict) -> ReviewResult:
    """Deterministic stand-in that inspects the same evidence a model would.

    It reports genuine data gaps rather than canned strings, so the trace stays
    meaningful when the pipeline runs without network access.
    """
    conflicts: list[str] = []

    if agent == "payment_agent":
        if facts.get("payment_row_count", 0) == 0:
            conflicts.append("payment_row_count=0: order has no payment row to reconcile")
        if facts.get("reconciled") is False:
            conflicts.append(
                f"reconciled=false: difference_brl={facts.get('difference_brl')} exceeds the 0.10 BRL tolerance"
            )
        if facts.get("reconciled") is None and facts.get("payment_total_brl", 0) > 0:
            conflicts.append(
                "expected_total_brl=null while payment_total_brl>0: order has no item row to reconcile against"
            )

    elif agent == "delivery_agent":
        if facts.get("delivered_at") is None and raw.get("order_status") == "delivered":
            conflicts.append("order_status=delivered but delivered_at is null")
        if facts.get("delivery_variance_hours") is None:
            conflicts.append("delivery_variance_hours=null: delivery timeline incomplete")
        if facts.get("carrier_handoff_at") is None and facts.get("seller_handoff_analysis"):
            conflicts.append("carrier_handoff_at=null: seller handoff variance cannot be evaluated")
        if facts.get("is_late_delivery") and not facts.get("late_handoff_seller_ids"):
            conflicts.append(
                "is_late_delivery=true with empty late_handoff_seller_ids: responsibility falls on the carrier"
            )

    elif agent == "customer_agent":
        if facts.get("customer_unique_id") is None:
            conflicts.append("customer_unique_id=null: customer identity unresolved")

    elif agent == "order_product_agent":
        if facts.get("item_count", 0) == 0:
            conflicts.append("item_count=0: no item row, product and seller context unavailable")
        if facts.get("item_count", 0) > 0 and not facts.get("category_names"):
            conflicts.append("category_names empty although the order has item rows")

    elif agent == "policy_agent":
        if facts.get("recommended_refund_brl", 0) > 0 and facts.get("case_status") != "action_required":
            conflicts.append("refund>0 but case_status is not action_required")

    return ReviewResult(agree=not conflicts, conflicts=conflicts, note="offline heuristic review", backend="offline")
