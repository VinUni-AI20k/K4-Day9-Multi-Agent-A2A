from __future__ import annotations

import json
import zipfile

import pytest

from dispute_resolution.batch_runner import (
    EXPECTED_CASE_FILENAMES,
    AgentBundle,
    BatchRunError,
    BatchRunner,
    create_submission_zip,
)
from tests.fakes import (
    FakeCustomerAgent,
    FakeDeliveryAgent,
    FakeModelRunner,
    FakeOrderAgent,
    FakePaymentAgent,
    FakePolicyAgent,
    FakeRepository,
    FakeVerifierAgent,
)


def _write_official_input_set(input_dir, case_json) -> None:
    input_dir.mkdir()
    for filename in EXPECTED_CASE_FILENAMES:
        payload = {**case_json, "case_id": filename.removesuffix(".json")}
        (input_dir / filename).write_text(
            json.dumps(payload), encoding="utf-8"
        )


def _agents() -> AgentBundle:
    return AgentBundle(
        customer_agent=FakeCustomerAgent(),
        order_agent=FakeOrderAgent(),
        payment_agent=FakePaymentAgent(),
        delivery_agent=FakeDeliveryAgent(),
        policy_agent=FakePolicyAgent(),
        verifier_agent=FakeVerifierAgent(),
    )


@pytest.mark.asyncio
async def test_batch_runner_creates_exact_50_outputs_trace_metadata_and_zip(
    tmp_path, case_json
):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    trace_path = tmp_path / "logging" / "trace.jsonl"
    metadata_path = tmp_path / "logging" / "metadata.json"
    _write_official_input_set(input_dir, case_json)

    route_for_one_case = [
        "customer_agent",
        "order_agent",
        "payment_agent",
        "delivery_agent",
        "policy_agent",
        "coordinator_assemble",
        "verifier_agent",
        "coordinator_finalize",
    ]
    runner = BatchRunner.from_agents(
        repository=FakeRepository(),
        model_runner=FakeModelRunner(routes=route_for_one_case * 50),
        agents=_agents(),
        trace_path=trace_path,
        metadata_path=metadata_path,
        run_id="batch-test",
    )

    summary = await runner.run(input_dir=input_dir, output_dir=output_dir)

    assert summary.case_count == 50
    assert sorted(path.name for path in output_dir.glob("*.json")) == list(
        EXPECTED_CASE_FILENAMES
    )
    assert json.loads(metadata_path.read_text(encoding="utf-8"))["runtime"][
        "case_count"
    ] == 50
    events = [
        json.loads(line)
        for line in trace_path.read_text(encoding="utf-8").splitlines()
    ]
    assert events[0]["event"] == "run_started"
    assert events[-1]["event"] == "run_completed"
    assert sum(event["event"] == "case_started" for event in events) == 50
    assert sum(event["event"] == "case_completed" for event in events) == 50

    archive = create_submission_zip(output_dir, tmp_path / "submission.zip")
    with zipfile.ZipFile(archive) as bundle:
        assert tuple(sorted(bundle.namelist())) == EXPECTED_CASE_FILENAMES


@pytest.mark.asyncio
async def test_batch_runner_requires_a_clean_output_directory(tmp_path, case_json):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "EC_001.json").write_text("{}", encoding="utf-8")
    _write_official_input_set(input_dir, case_json)

    runner = BatchRunner.from_agents(
        repository=FakeRepository(),
        model_runner=FakeModelRunner(),
        agents=_agents(),
        trace_path=tmp_path / "trace.jsonl",
        metadata_path=tmp_path / "metadata.json",
    )

    with pytest.raises(BatchRunError, match="clean directory"):
        await runner.run(input_dir=input_dir, output_dir=output_dir)
