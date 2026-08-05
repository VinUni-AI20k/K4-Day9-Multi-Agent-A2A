import importlib
import json
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

# Ensure root project directory is in sys.path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

import pytest
from src.datastore import datastore
from src.contracts import OrderBundle
from src.config import FIXTURES_DIR, LLM_MODEL, LLM_PARAM_SIZE_B


EXPECTED_FIXTURES = {f"EC_{index:03d}.json" for index in range(1, 13)}


def _fixture(case_id: str) -> OrderBundle:
    return OrderBundle.model_validate_json(
        (FIXTURES_DIR / f"{case_id}.json").read_text(encoding="utf-8")
    )


def _timestamp(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def _expected_total(bundle: OrderBundle) -> float | None:
    if not bundle.items:
        return None
    return round(sum(item.price + item.freight_value for item in bundle.items), 2)


def _payment_total(bundle: OrderBundle) -> float:
    return round(sum(payment.payment_value for payment in bundle.payments), 2)


def _is_late(bundle: OrderBundle) -> bool:
    order = bundle.order
    return bool(
        order
        and order.order_delivered_customer_date
        and order.order_estimated_delivery_date
        and _timestamp(order.order_delivered_customer_date)
        > _timestamp(order.order_estimated_delivery_date)
    )


def _has_late_seller(bundle: OrderBundle) -> bool:
    order = bundle.order
    if not order or not order.order_delivered_carrier_date:
        return False
    carrier = _timestamp(order.order_delivered_carrier_date)
    return any(carrier > _timestamp(item.shipping_limit_date) for item in bundle.items)

def test_datastore_load():
    datastore.load_data()
    assert datastore._loaded is True
    assert len(datastore.orders) > 0


def test_datastore_load_is_idempotent():
    datastore.load_data()
    item_count = sum(len(rows) for rows in datastore.order_items.values())
    payment_count = sum(len(rows) for rows in datastore.order_payments.values())

    datastore.load_data()

    assert sum(len(rows) for rows in datastore.order_items.values()) == item_count
    assert sum(len(rows) for rows in datastore.order_payments.values()) == payment_count
    assert datastore.seller_ids
    assert datastore.review_order_ids
    assert datastore.geolocation_zip_prefixes

def test_datastore_get_bundle_found():
    # EC_001 claimed_order_id
    bundle = datastore.get_bundle('9b75cdaf2d85857ef023980e15d01546')
    assert isinstance(bundle, OrderBundle)
    assert bundle.found is True
    assert bundle.order is not None
    assert bundle.order.order_id == '9b75cdaf2d85857ef023980e15d01546'
    assert len(bundle.items) > 0
    assert len(bundle.payments) > 0

def test_datastore_get_bundle_not_found():
    bundle = datastore.get_bundle('non_existent_order_id_12345')
    assert isinstance(bundle, OrderBundle)
    assert bundle.found is False
    assert bundle.order is None
    assert bundle.items == []
    assert bundle.payments == []

def test_12_fixtures_exist():
    fixture_files = sorted(FIXTURES_DIR.glob("EC_*.json"))

    assert {path.name for path in fixture_files} == EXPECTED_FIXTURES
    for fixture_file in fixture_files:
        assert isinstance(
            OrderBundle.model_validate_json(fixture_file.read_text(encoding="utf-8")),
            OrderBundle,
        )


@pytest.mark.parametrize(
    ("scenario", "case_id"),
    [
        ("delivered_on_time", "EC_001"),
        ("late_due_to_seller", "EC_002"),
        ("late_due_to_carrier", "EC_003"),
        ("canceled_with_payment", "EC_004"),
        ("unavailable_with_payment", "EC_012"),
        ("reconciled_split_payment", "EC_008"),
        ("split_payment_mismatch", "EC_006"),
        ("no_item_rows", "EC_012"),
        ("multi_seller", "EC_005"),
        ("repeat_customer", "EC_001"),
        ("more_than_five_items", "EC_009"),
        ("order_not_found", "EC_011"),
    ],
)
def test_fixture_scenario_coverage(scenario: str, case_id: str):
    bundle = _fixture(case_id)
    predicates = {
        "delivered_on_time": lambda: bundle.found and not _is_late(bundle),
        "late_due_to_seller": lambda: _is_late(bundle) and _has_late_seller(bundle),
        "late_due_to_carrier": lambda: _is_late(bundle) and not _has_late_seller(bundle),
        "canceled_with_payment": lambda: bool(
            bundle.order
            and bundle.order.order_status == "canceled"
            and _payment_total(bundle) > 0
        ),
        "unavailable_with_payment": lambda: bool(
            bundle.order
            and bundle.order.order_status == "unavailable"
            and _payment_total(bundle) > 0
        ),
        "reconciled_split_payment": lambda: bool(
            len(bundle.payments) >= 2
            and _expected_total(bundle) is not None
            and abs(_payment_total(bundle) - _expected_total(bundle)) <= 0.10
        ),
        "split_payment_mismatch": lambda: bool(
            len(bundle.payments) >= 2
            and _expected_total(bundle) is not None
            and abs(_payment_total(bundle) - _expected_total(bundle)) > 0.10
        ),
        "no_item_rows": lambda: not bundle.items,
        "multi_seller": lambda: len({item.seller_id for item in bundle.items}) >= 2,
        "repeat_customer": lambda: bool(bundle.sibling_order_ids),
        "more_than_five_items": lambda: len(bundle.items) > 5,
        "order_not_found": lambda: not bundle.found,
    }

    assert predicates[scenario](), f"{case_id} does not cover {scenario}"


def test_model_declaration_passes_parameter_hard_gate():
    assert LLM_MODEL == "Qwen/Qwen2.5-7B-Instruct"
    assert LLM_PARAM_SIZE_B == pytest.approx(7.6)


def test_llm_client_sets_request_timeout():
    from src.llm import LLMClient

    captured = {}

    def create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
            usage=SimpleNamespace(prompt_tokens=2, completion_tokens=1),
        )

    client = LLMClient()
    client.api_key = "test-key"
    client.base_url = "https://provider.example/v1"
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    payload, _, tokens_in, tokens_out = client.generate_json("system", "user")

    assert payload == {"ok": True}
    assert captured["timeout"] > 0
    assert tokens_in == 2
    assert tokens_out == 1


def test_trace_writer_emits_contract_records_with_monotonic_sequence(tmp_path):
    from src.trace import TraceWriter

    writer = TraceWriter("run_test", log_dir=tmp_path)

    writer.emit("case_start", case_id="EC_001")
    writer.emit("case_end", case_id="EC_001", status="success")

    records = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [record["seq"] for record in records] == [1, 2]
    assert all("ts" in record and "timestamp" not in record for record in records)
    assert all(record["run_id"] == "run_test" for record in records)


def test_trace_writer_is_thread_safe(tmp_path):
    from src.trace import TraceWriter

    writer = TraceWriter("run_parallel", log_dir=tmp_path)
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(
            executor.map(
                lambda index: writer.emit(
                    "agent_start",
                    case_id="EC_001",
                    from_agent="customer_agent",
                    question=f"question-{index}",
                ),
                range(20),
            )
        )

    records = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(records) == 20
    assert sorted(record["seq"] for record in records) == list(range(1, 21))


def test_package_refuses_incomplete_output(tmp_path, monkeypatch):
    package_module = importlib.import_module("tools.package")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "EC_001.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(package_module, "OUTPUT_DIR", output_dir)

    archive = tmp_path / "submission.zip"
    with pytest.raises(ValueError, match="exactly 50"):
        package_module.package_submission(archive)

    assert not archive.exists()


def test_package_contains_exact_output_tree_and_compliant_metadata(tmp_path, monkeypatch):
    package_module = importlib.import_module("tools.package")
    graph_module = importlib.import_module("src.graph")
    from src.trace import TraceWriter

    output_dir = tmp_path / "output"
    log_dir = tmp_path / "logging"
    output_dir.mkdir()
    for index in range(1, 51):
        case_id = f"EC_{index:03d}"
        (output_dir / f"{case_id}.json").write_text(
            graph_module.build_empty_case_output(case_id).model_dump_json(indent=2),
            encoding="utf-8",
        )
    (output_dir / ".DS_Store").write_text("ignored", encoding="utf-8")
    monkeypatch.setattr(package_module, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(package_module, "LOG_DIR", log_dir)
    writer = TraceWriter("run_package_test", log_dir=log_dir)
    for index in range(1, 51):
        case_id = f"EC_{index:03d}"
        writer.emit("case_start", case_id=case_id)
        for question_index in range(6):
            writer.emit(
                "agent_start",
                case_id=case_id,
                from_agent="customer_agent",
                question=f"question-{question_index}",
            )
        writer.emit("case_end", case_id=case_id, status="success")

    archive_path = package_module.package_submission(tmp_path / "submission.zip")

    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist() == [
            f"output/EC_{index:03d}.json" for index in range(1, 51)
        ]
    metadata = json.loads((log_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["cohort"] == "K4"
    assert metadata["policy_version"] == "EC_POLICY_V2"
    assert metadata["models"][0]["parameter_size_b"] == pytest.approx(7.6)
    assert metadata["runtime"]["language"] == "python"


def test_repair_node_increments_round_and_emits_trace(tmp_path):
    graph_module = importlib.import_module("src.graph")
    graph_module.tracer.start_run("run_repair_test", log_dir=tmp_path)

    update = graph_module.node_repair(
        {
            "case_id": "EC_001",
            "repair_round": 0,
            "verifier_errors": ["G1_SCHEMA_OUTPUT"],
        }
    )

    assert update["repair_round"] == 1
    assert update["input_payload"]["_verifier_errors"] == ["G1_SCHEMA_OUTPUT"]
    record = json.loads(
        (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["event"] == "repair"
    assert record["repair_round"] == 1


def test_coordinator_questions_are_preserved_in_declared_graph_state(monkeypatch):
    graph_module = importlib.import_module("src.graph")
    questions = {
        "customer_question": "customer-specific",
        "order_product_question": "order-specific",
        "payment_question": "payment-specific",
        "delivery_question": "delivery-specific",
    }
    monkeypatch.setattr(
        graph_module.llm_client,
        "generate_json",
        lambda *args, **kwargs: (questions, 1, 2, 3),
    )
    payload = {
        "customer_request": {"message": "help"},
        "investigation_scope": {},
    }

    update = graph_module.node_coordinator(
        {"case_id": "EC_001", "input_payload": payload}
    )

    assert update["input_payload"]["_coordinator_questions"] == questions
    assert "_coordinator_questions" not in payload


def test_base_agent_enforces_processing_timeout(tmp_path):
    from src.agents.base import BaseAgent
    from src.trace import tracer

    class SlowAgent(BaseAgent):
        def __init__(self):
            super().__init__("customer_agent", timeout_seconds=0.01)

        def process(self, state):
            time.sleep(0.05)
            return {}, [], [], "late"

    tracer.start_run("run_timeout_test", log_dir=tmp_path)
    with pytest.raises(TimeoutError, match="exceeded"):
        SlowAgent().run({"case_id": "EC_001"})


def test_missing_order_produces_safe_empty_skeleton(tmp_path):
    graph_module = importlib.import_module("src.graph")
    graph_module.tracer.start_run("run_missing_test", log_dir=tmp_path)
    missing_bundle = datastore.get_bundle("00000000000000000000000000000000")

    result = graph_module.node_verifier(
        {
            "case_id": "EC_011",
            "bundle": missing_bundle,
            "handoffs": [],
            "repair_round": 0,
        }
    )
    output = result["final_output"]

    assert output["case_assessment"] == {
        "primary_issue": "unsupported_late_claim",
        "secondary_issues": [],
        "case_status": "no_action",
        "confidence": 0.1,
    }
    assert output["affected_entities"] == {
        "order_ids": [],
        "item_ids": [],
        "seller_ids": [],
        "payment_ids": [],
    }
    assert output["root_cause_analysis"] == {
        "ranked_causes": [],
        "responsible_parties": [],
    }
    assert output["evidence_ids"] == []


def test_main_returns_failure_for_invalid_single_case(tmp_path, monkeypatch):
    main_module = importlib.import_module("src.main")
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "EC_999.json").write_text("not-json", encoding="utf-8")
    monkeypatch.setattr(main_module, "INPUT_DIR", input_dir)
    monkeypatch.setattr(sys, "argv", ["src.main", "--case", "EC_999"])
    main_module.tracer.start_run("run_cli_test", log_dir=tmp_path / "logs")

    assert main_module.main() == 1


def test_process_case_reports_exhausted_verifier_failure(tmp_path, monkeypatch):
    main_module = importlib.import_module("src.main")
    case_file = tmp_path / "EC_001.json"
    case_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        main_module,
        "app_graph",
        SimpleNamespace(
            invoke=lambda state: {"verifier_errors": ["G1_SCHEMA_OUTPUT"]}
        ),
    )
    main_module.tracer.start_run("run_failed_case", log_dir=tmp_path / "logging")

    assert not main_module.process_case(case_file)
    final_record = json.loads(
        (tmp_path / "logging" / "trace.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()[-1]
    )
    assert final_record["event"] == "case_end"
    assert final_record["status"] == "failed"


def test_process_case_runs_stub_graph_and_writes_schema_valid_output(tmp_path, monkeypatch):
    graph_module = importlib.import_module("src.graph")
    main_module = importlib.import_module("src.main")
    output_dir = tmp_path / "output"
    monkeypatch.setattr(graph_module, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(main_module, "OUTPUT_DIR", output_dir)
    graph_module.tracer.start_run("run_e2e_test", log_dir=tmp_path / "logging")

    assert main_module.process_case(root_dir / "data" / "input" / "EC_001.json")

    output_file = output_dir / "EC_001.json"
    assert output_file.exists()
    from src.contracts import CaseOutput

    output = CaseOutput.model_validate_json(output_file.read_text(encoding="utf-8"))
    assert output.case_id == "EC_001"
    trace_records = [
        json.loads(line)
        for line in (tmp_path / "logging" / "trace.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert trace_records[0]["event"] == "case_start"
    assert trace_records[-1]["event"] == "case_end"
    assert all(record["run_id"] == "run_e2e_test" for record in trace_records)
