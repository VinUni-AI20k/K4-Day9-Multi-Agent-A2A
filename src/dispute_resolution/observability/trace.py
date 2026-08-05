"""Local audit trace for the latest 50-case run."""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TraceEventName = Literal[
    "run_started",
    "case_started",
    "agent_started",
    "tool_result",
    "agent_response",
    "handoff",
    "validation_result",
    "case_completed",
    "case_failed",
    "run_completed",
]

_SECRET_KEYS = {"api_key", "authorization", "openai_api_key", "secret", "token"}
_SECRET_VALUE_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]+", re.IGNORECASE),
)


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _sanitize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _sanitize(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if key.lower() in _SECRET_KEYS else _sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        sanitized = value
        for pattern in _SECRET_VALUE_PATTERNS:
            sanitized = pattern.sub("[REDACTED]", sanitized)
        return sanitized
    return value


class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    timestamp_utc: str = Field(default_factory=utc_now)
    event: TraceEventName
    case_id: str | None = None
    producer: str
    consumer: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class JsonlTraceWriter:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._active_run_id: str | None = None

    @property
    def active_run_id(self) -> str | None:
        return self._active_run_id

    def start_run(self, run_id: str, *, payload: dict[str, Any] | None = None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self.path.write_text("", encoding="utf-8")
            self._active_run_id = run_id
        self.emit(
            "run_started",
            producer="coordinator",
            payload=payload or {},
        )

    def finish_run(self, *, payload: dict[str, Any] | None = None) -> None:
        self.emit("run_completed", producer="coordinator", payload=payload or {})
        self._active_run_id = None

    def emit(
        self,
        event: TraceEventName,
        *,
        producer: str,
        case_id: str | None = None,
        consumer: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        if self._active_run_id is None:
            raise RuntimeError("start_run() must be called before emitting trace events")
        trace_event = TraceEvent(
            run_id=self._active_run_id,
            event=event,
            case_id=case_id,
            producer=producer,
            consumer=consumer,
            payload=_sanitize(payload or {}),
        )
        line = trace_event.model_dump_json(exclude_none=True) + "\n"
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line)
