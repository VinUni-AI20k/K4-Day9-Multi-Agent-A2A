from __future__ import annotations

import json

from dispute_resolution.config import FRAMEWORK_VERSION, MODEL_NAME, MODEL_PARAMETER_SIZE
from dispute_resolution.observability.metadata import build_metadata, write_metadata
from dispute_resolution.observability.trace import JsonlTraceWriter


def test_new_trace_run_truncates_old_events_and_redacts_secrets(tmp_path):
    path = tmp_path / "trace.jsonl"
    trace = JsonlTraceWriter(path)
    trace.start_run("old-run")
    trace.emit("case_started", producer="coordinator", case_id="EC_999")

    trace.start_run("new-run", payload={"api_key": "secret-value"})
    trace.emit(
        "case_failed",
        producer="coordinator",
        payload={"message": "request failed with Bearer abc.def.ghi"},
    )
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(lines) == 2
    assert lines[0]["run_id"] == "new-run"
    assert lines[0]["payload"]["api_key"] == "[REDACTED]"
    assert lines[1]["payload"]["message"] == "request failed with [REDACTED]"


def test_metadata_uses_hardcoded_truthful_values(tmp_path):
    metadata = build_metadata(
        run_id="run-test", case_count=50, duration_seconds=12.345
    )
    assert metadata.model.name == MODEL_NAME
    assert metadata.model.parameter_size == MODEL_PARAMETER_SIZE
    assert metadata.framework.version == FRAMEWORK_VERSION
    assert metadata.runtime.case_count == 50

    destination = tmp_path / "metadata.json"
    write_metadata(metadata, destination)
    written = json.loads(destination.read_text())
    assert written["model"]["parameter_size"] == "not_publicly_disclosed"
