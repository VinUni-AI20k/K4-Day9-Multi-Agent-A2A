"""One-line-per-case JSONL tracing for the latest run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import POLICY_VERSION
from .schemas import TraceEvent


class TraceWriter:
    def __init__(self, path: str | Path, reset: bool = True) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if reset:
            self.path.write_text("", encoding="utf-8")

    def record_case(
        self,
        case_id: str,
        claimed_order_id: str,
        steps: list[dict[str, Any]],
    ) -> None:
        event = TraceEvent(
            case_id=case_id,
            claimed_order_id=claimed_order_id,
            policy_version=POLICY_VERSION,
            steps=steps,
        )
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(
                json.dumps(
                    event.model_dump(mode="json", exclude_none=True),
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                )
            )
            handle.write("\n")
