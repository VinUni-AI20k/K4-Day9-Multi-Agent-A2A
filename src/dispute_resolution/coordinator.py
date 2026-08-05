"""Public one-case Coordinator API consumed by the team's batch runner."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from dispute_resolution.graph import build_graph
from dispute_resolution.runtime import RuntimeServices
from dispute_resolution.schemas.case import CaseInput, CaseOutput


class Coordinator:
    def __init__(self, services: RuntimeServices) -> None:
        self.services = services
        self.graph = build_graph(services)

    async def ainvoke_case(self, case_json: dict[str, Any]) -> CaseOutput:
        candidate_case_id = case_json.get("case_id")
        case_id = candidate_case_id if isinstance(candidate_case_id, str) else None
        try:
            case = CaseInput.model_validate(case_json)
        except ValidationError as exc:
            self.services.trace.emit(
                "case_failed",
                case_id=case_id,
                producer="coordinator",
                payload={"error_type": "InputValidationError", "message": str(exc)},
            )
            raise

        try:
            final_state = await self.graph.ainvoke(
                {"run_id": self.services.run_id, "case": case, "errors": []}
            )
            output = final_state.get("draft_output")
            if not isinstance(output, CaseOutput):
                raise RuntimeError("Graph completed without a CaseOutput")
            self.services.trace.emit(
                "case_completed",
                case_id=case.case_id,
                producer="coordinator",
                payload={
                    "primary_issue": output.case_assessment.primary_issue,
                    "recommended_refund_brl": (
                        output.financial_resolution.recommended_refund_brl
                    ),
                },
            )
            return output
        except Exception as exc:
            self.services.trace.emit(
                "case_failed",
                case_id=case.case_id,
                producer="coordinator",
                payload={"error_type": type(exc).__name__, "message": str(exc)},
            )
            raise
