import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from src.config import LOG_DIR
from src.contracts import TraceRecord


def new_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    return f"run_{timestamp}"


class TraceWriter:
    """Write one schema-valid JSONL trace for a single application run."""

    def __init__(self, run_id: str, log_dir: Path = LOG_DIR):
        self.run_id = run_id
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.file_path = self.log_dir / "trace.jsonl"
        self._lock = threading.Lock()
        self._sequence = 0

        # A new writer represents a new run, so old trace content is replaced.
        self.file_path.write_text("", encoding="utf-8")

    def emit(self, event: str, *, case_id: str, **kwargs: Any) -> TraceRecord:
        """Validate and append one event while allocating sequence atomically."""
        with self._lock:
            self._sequence += 1
            record = TraceRecord(
                ts=datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
                    "+00:00", "Z"
                ),
                run_id=self.run_id,
                case_id=case_id,
                seq=self._sequence,
                event=event,
                **kwargs,
            )
            with self.file_path.open("a", encoding="utf-8") as trace_file:
                trace_file.write(
                    json.dumps(record.model_dump(exclude_none=True), ensure_ascii=False)
                    + "\n"
                )
            return record


class TraceManager:
    """Stable proxy shared by graph/agents and configured once by the CLI."""

    def __init__(self) -> None:
        self._writer: Optional[TraceWriter] = None
        self._lock = threading.Lock()

    def start_run(
        self, run_id: Optional[str] = None, log_dir: Path = LOG_DIR
    ) -> TraceWriter:
        with self._lock:
            self._writer = TraceWriter(run_id or new_run_id(), log_dir=log_dir)
            return self._writer

    def _get_writer(self) -> TraceWriter:
        if self._writer is None:
            return self.start_run()
        return self._writer

    def emit(self, event: str, *, case_id: str, **kwargs: Any) -> TraceRecord:
        return self._get_writer().emit(event, case_id=case_id, **kwargs)

    @property
    def run_id(self) -> Optional[str]:
        return self._writer.run_id if self._writer else None

    @property
    def file_path(self) -> Path:
        return self._get_writer().file_path


tracer = TraceManager()


__all__ = ["TraceManager", "TraceWriter", "new_run_id", "tracer"]
