"""Verifier agent — OWNED BY PERSON C."""

from __future__ import annotations

from src.agents.base import TraceLogger
from src.schema.verifier import verify_output
from src.types import CaseOutput


def run_verifier_agent(
    case_id: str,
    output: CaseOutput,
    trace: TraceLogger,
) -> list[str]:
    errors = verify_output(output)
    trace.log(
        case_id=case_id,
        agent="verifier",
        action="verify",
        input_data={"case_id": case_id},
        output_data={"error_count": len(errors), "errors": errors},
        error="; ".join(errors) if errors else None,
    )
    return errors
