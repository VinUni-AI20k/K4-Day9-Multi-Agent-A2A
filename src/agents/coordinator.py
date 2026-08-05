"""
Coordinator — OWNED BY PERSON D.

Orchestrates agents. Only Person D edits this file (unless agreed in standup).
"""

from __future__ import annotations

import json
from pathlib import Path

from src.agents.base import TraceLogger
from src.agents.customer_agent import run_customer_agent
from src.agents.delivery_agent import run_delivery_agent
from src.agents.order_product_agent import run_order_product_agent
from src.agents.payment_agent import run_payment_agent
from src.agents.policy_agent import run_policy_agent
from src.agents.verifier_agent import run_verifier_agent
from src.data.repository import OlistRepositoryProtocol
from src.schema.builder import build_output
from src.types import CaseInput, CaseOutput


def process_case(
    repo: OlistRepositoryProtocol,
    case_input: CaseInput,
    trace: TraceLogger,
) -> CaseOutput:
    """
    Person D: wire full pipeline. Optional LLM wrapper around dispatch steps.

    Flow:
      1. Load order, items, payments from repo
      2. Run customer + order_product + delivery + payment agents
      3. Run policy agent
      4. build_output()
      5. run_verifier_agent() — raise or log if errors
    """
    order_id = case_input["customer_request"]["claimed_order_id"]
    order = repo.get_order(order_id)
    items = repo.get_items(order_id)
    payments = repo.get_payments(order_id)

    trace.log(
        case_id=case_input["case_id"],
        agent="coordinator",
        action="start_case",
        input_data={"order_id": order_id},
    )

    customer = run_customer_agent(repo, case_input, order, trace)
    order_product = run_order_product_agent(repo, case_input, order_id, items, trace)
    delivery = run_delivery_agent(case_input, order, items, trace)
    payment_recon = run_payment_agent(case_input, items, payments, trace)
    policy = run_policy_agent(
        case_input,
        order,
        items,
        payments,
        delivery,
        payment_recon,
        customer,
        order_product,
        trace,
    )

    output = build_output(
        case_input,
        order_id,
        customer,
        order_product,
        delivery,
        payment_recon,
        policy,
        payments,
    )

    errors = run_verifier_agent(case_input["case_id"], output, trace)
    if errors:
        raise ValueError(f"Verifier failed for {case_input['case_id']}: {errors}")

    trace.log(
        case_id=case_input["case_id"],
        agent="coordinator",
        action="complete_case",
        output_data={"case_id": case_input["case_id"]},
    )
    return output


def load_case_input(path: Path) -> CaseInput:
    return json.loads(path.read_text(encoding="utf-8"))


def write_case_output(path: Path, output: CaseOutput) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
