"""Member 1's release runner for all 50 official investigation cases."""

from __future__ import annotations

import json
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from dispute_resolution.agents.protocols import (
    CustomerAgent,
    DeliveryAgent,
    OrderAgent,
    PaymentAgent,
    PolicyAgent,
    VerifierAgent,
)
from dispute_resolution.coordinator import Coordinator
from dispute_resolution.data.protocol import DataRepository
from dispute_resolution.model import ModelRunner
from dispute_resolution.observability.metadata import build_metadata, write_metadata
from dispute_resolution.observability.trace import JsonlTraceWriter, utc_now
from dispute_resolution.router import LLMRouterAgent
from dispute_resolution.runtime import RuntimeServices

EXPECTED_CASE_FILENAMES = tuple(f"EC_{number:03d}.json" for number in range(1, 51))


class BatchRunError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class AgentBundle:
    customer_agent: CustomerAgent
    order_agent: OrderAgent
    payment_agent: PaymentAgent
    delivery_agent: DeliveryAgent
    policy_agent: PolicyAgent
    verifier_agent: VerifierAgent


@dataclass(frozen=True, slots=True)
class BatchSummary:
    run_id: str
    case_count: int
    duration_seconds: float
    output_dir: Path
    trace_path: Path
    metadata_path: Path


class BatchRunner:
    """Coordinates one clean, sequential, fully auditable 50-case release run."""

    def __init__(
        self,
        *,
        coordinator: Coordinator,
        trace: JsonlTraceWriter,
        run_id: str,
        metadata_path: str | Path,
    ) -> None:
        self._coordinator = coordinator
        self._trace = trace
        self._run_id = run_id
        self._metadata_path = Path(metadata_path)

    @classmethod
    def from_agents(
        cls,
        *,
        repository: DataRepository,
        model_runner: ModelRunner,
        agents: AgentBundle,
        trace_path: str | Path = "logging/trace.jsonl",
        metadata_path: str | Path = "logging/metadata.json",
        run_id: str | None = None,
    ) -> "BatchRunner":
        active_run_id = run_id or f"run-{uuid.uuid4().hex}"
        trace = JsonlTraceWriter(trace_path)
        trace.start_run(active_run_id, payload={"expected_case_count": 50})
        services = RuntimeServices(
            run_id=active_run_id,
            repository=repository,
            model_runner=model_runner,
            trace=trace,
            router_agent=LLMRouterAgent(),
            customer_agent=agents.customer_agent,
            order_agent=agents.order_agent,
            payment_agent=agents.payment_agent,
            delivery_agent=agents.delivery_agent,
            policy_agent=agents.policy_agent,
            verifier_agent=agents.verifier_agent,
        )
        return cls(
            coordinator=Coordinator(services),
            trace=trace,
            run_id=active_run_id,
            metadata_path=metadata_path,
        )

    async def run(
        self,
        *,
        input_dir: str | Path = "input",
        output_dir: str | Path = "output",
    ) -> BatchSummary:
        input_paths = _validated_input_paths(Path(input_dir))
        destination = Path(output_dir)
        _assert_output_is_empty(destination)
        started_at = utc_now()
        started = time.perf_counter()
        completed = 0

        try:
            for input_path in input_paths:
                case_json = json.loads(input_path.read_text(encoding="utf-8"))
                output = await self._coordinator.ainvoke_case(case_json)
                _write_json_atomically(destination / input_path.name, output.model_dump(mode="json"))
                completed += 1
        except Exception as exc:
            duration = time.perf_counter() - started
            self._finish_and_write_metadata(
                case_count=completed,
                duration_seconds=duration,
                started_at=started_at,
                status="failed",
            )
            raise BatchRunError(f"Batch failed after {completed} cases") from exc

        duration = time.perf_counter() - started
        _assert_exact_output_set(destination)
        self._finish_and_write_metadata(
            case_count=completed,
            duration_seconds=duration,
            started_at=started_at,
            status="completed",
        )
        return BatchSummary(
            run_id=self._run_id,
            case_count=completed,
            duration_seconds=round(duration, 2),
            output_dir=destination,
            trace_path=self._trace.path,
            metadata_path=self._metadata_path,
        )

    def _finish_and_write_metadata(
        self,
        *,
        case_count: int,
        duration_seconds: float,
        started_at: str,
        status: str,
    ) -> None:
        self._trace.finish_run(
            payload={"status": status, "case_count": case_count}
        )
        metadata = build_metadata(
            run_id=self._run_id,
            case_count=case_count,
            duration_seconds=duration_seconds,
            started_at=started_at,
        )
        write_metadata(metadata, self._metadata_path)


def create_submission_zip(output_dir: str | Path, destination: str | Path) -> Path:
    """Create a ZIP containing exactly the required 50 output JSON files."""

    source = Path(output_dir)
    _assert_exact_output_set(source)
    archive = Path(destination)
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for filename in EXPECTED_CASE_FILENAMES:
            bundle.write(source / filename, arcname=filename)
    return archive


def _validated_input_paths(input_dir: Path) -> list[Path]:
    actual = {path.name for path in input_dir.glob("EC_*.json")}
    expected = set(EXPECTED_CASE_FILENAMES)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise BatchRunError(f"Invalid input set; missing={missing}, extra={extra}")
    return [input_dir / filename for filename in EXPECTED_CASE_FILENAMES]


def _assert_output_is_empty(output_dir: Path) -> None:
    existing = sorted(path.name for path in output_dir.glob("*.json")) if output_dir.exists() else []
    if existing:
        raise BatchRunError(
            "Output directory has JSON files already; use a clean directory for a release run: "
            + ", ".join(existing)
        )
    output_dir.mkdir(parents=True, exist_ok=True)


def _assert_exact_output_set(output_dir: Path) -> None:
    actual = {path.name for path in output_dir.glob("*.json")}
    expected = set(EXPECTED_CASE_FILENAMES)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise BatchRunError(f"Invalid output set; missing={missing}, extra={extra}")


def _write_json_atomically(destination: Path, payload: dict[str, Any]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=destination.parent,
        prefix=f".{destination.stem}-",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        json.dump(payload, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(destination)
