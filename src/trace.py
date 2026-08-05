import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from src.config import LOG_DIR

class TraceWriter:
    _instance: Optional['TraceWriter'] = None
    _lock = threading.Lock()

    def __init__(self, run_id: str = "default_run", log_dir: Path = LOG_DIR):
        self.run_id = run_id
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.file_path = self.log_dir / "trace.jsonl"
        
        # Open file in "w" mode on initialization (overwrite per run)
        with self._lock:
            with open(self.file_path, "w", encoding="utf-8") as f:
                pass  # Truncate file

    def emit(self, event: str, **kwargs: Any) -> None:
        """Thread-safe event logging"""
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "event": event,
            **kwargs
        }
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            with open(self.file_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

# Default global tracer
tracer = TraceWriter()
