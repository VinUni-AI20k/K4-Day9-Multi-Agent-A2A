"""Thread-safe JSONL trace writer.

Four domain agents run in one superstep, so every emit contends for the same
file handle; a lock plus a per-run monotonic sequence keeps the log readable.
The file is opened in "w" mode: the rubric asks for the latest run only.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import MODEL_NAME, TRACE_PATH


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_run_id() -> str:
    return "run_" + datetime.now().strftime("%Y%m%d_%H%M%S")


class TraceWriter:
    """Append trace records for a single run."""

    def __init__(self, run_id: str, path: Path | str = TRACE_PATH, enabled: bool = True) -> None:
        self.run_id = run_id
        self.path = Path(path)
        self.enabled = enabled
        self._lock = threading.Lock()
        self._seq = 0
        self._counts: dict[str, int] = {}
        if self.enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = self.path.open("w", encoding="utf-8")
        else:
            self._fh = None

    # -- emit -------------------------------------------------------------
    def emit(self, event: str, case_id: str, **fields: Any) -> None:
        if not self.enabled or self._fh is None:
            return
        with self._lock:
            self._seq += 1
            self._counts[event] = self._counts.get(event, 0) + 1
            record: dict[str, Any] = {
                "ts": utc_now(),
                "run_id": self.run_id,
                "case_id": case_id,
                "seq": self._seq,
                "event": event,
            }
            record.update({k: v for k, v in fields.items() if v is not None})
            record.setdefault("model", MODEL_NAME)
            self._fh.write(json.dumps(record, ensure_ascii=False, default=_default) + "\n")
            self._fh.flush()

    def emit_handoff(self, handoff: Any, latency_ms: float | None = None) -> None:
        """Emit a full A2A envelope so the trace proves real handoffs."""
        data = handoff.model_dump() if hasattr(handoff, "model_dump") else dict(handoff)
        facts = data.get("facts")
        self.emit(
            "handoff",
            case_id=data["ticket_id"],
            from_agent=data.get("from_agent"),
            to_agent=data.get("to_agent"),
            question=data.get("question"),
            facts=facts if isinstance(facts, dict) else None,
            evidence_ids=data.get("evidence_ids") or None,
            missing_or_conflicting=data.get("missing_or_conflicting") or None,
            next_suggestion=data.get("next_suggestion"),
            latency_ms=latency_ms,
        )

    # -- lifecycle --------------------------------------------------------
    @property
    def counts(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counts)

    @property
    def lines(self) -> int:
        return self._seq

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                self._fh.close()
                self._fh = None

    def __enter__(self) -> "TraceWriter":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class NullTrace:
    """No-op writer for unit tests."""

    run_id = "test"
    lines = 0
    counts: dict[str, int] = {}

    def emit(self, *a: Any, **k: Any) -> None:  # noqa: D102
        return

    def emit_handoff(self, *a: Any, **k: Any) -> None:  # noqa: D102
        return

    def close(self) -> None:  # noqa: D102
        return


def _default(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return str(obj)
