from __future__ import annotations

import json
from pathlib import Path

import pytest

from dispute_resolution.observability.trace import JsonlTraceWriter
from dispute_resolution.runtime import RuntimeServices
from tests.fakes import (
    FakeCustomerAgent,
    FakeDeliveryAgent,
    FakeModelRunner,
    FakeOrderAgent,
    FakePaymentAgent,
    FakePolicyAgent,
    FakeRepository,
    FakeRouterAgent,
    FakeVerifierAgent,
)


@pytest.fixture
def case_json() -> dict:
    return {
        "case_id": "EC_001",
        "customer_request": {
            "language": "vi",
            "message": "Điều tra order",
            "claimed_order_id": "order-001",
        },
        "investigation_scope": {
            "include_customer_history": True,
            "include_product_context": True,
        },
        "policy_version": "EC_POLICY_V2",
    }


@pytest.fixture
def service_factory(tmp_path: Path):
    def factory(
        *,
        wrong_case_id: bool = False,
        verifier_valid: bool = True,
        routes: list[str] | None = None,
    ):
        trace = JsonlTraceWriter(tmp_path / "trace.jsonl")
        trace.start_run("run-test")
        model = FakeModelRunner(routes=routes)
        services = RuntimeServices(
            run_id="run-test",
            repository=FakeRepository(),
            model_runner=model,
            trace=trace,
            router_agent=FakeRouterAgent(),
            customer_agent=FakeCustomerAgent(),
            order_agent=FakeOrderAgent(wrong_case_id=wrong_case_id),
            payment_agent=FakePaymentAgent(),
            delivery_agent=FakeDeliveryAgent(),
            policy_agent=FakePolicyAgent(),
            verifier_agent=FakeVerifierAgent(valid=verifier_valid),
        )
        return services, model, trace

    return factory


def read_trace(trace: JsonlTraceWriter) -> list[dict]:
    return [json.loads(line) for line in trace.path.read_text(encoding="utf-8").splitlines()]
