"""
Trace logger — shared utility (Person D owns usage, everyone calls it).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.types import TraceEntry


class TraceLogger:
    """Append-only JSONL logger. Overwrite file at start of batch run."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def reset(self) -> None:
        self.path.write_text("", encoding="utf-8")

    def log(
        self,
        *,
        case_id: str,
        agent: str,
        action: str,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        entry: TraceEntry = {
            "case_id": case_id,
            "agent": agent,
            "action": action,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        if input_data is not None:
            entry["input"] = input_data
        if output_data is not None:
            entry["output"] = output_data
        if error is not None:
            entry["error"] = error
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
