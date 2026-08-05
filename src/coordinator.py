"""Coordinator that routes specialist handoffs and writes final artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .agents import (
    CustomerAgent,
    DeliveryAgent,
    OrderProductAgent,
    PaymentAgent,
    PolicyAgent,
)
from .config import POLICY_VERSION
from .data_repository import OlistRepository
from .local_model import LocalModelClient
from .output_builder import OutputBuilder
from .schemas import InputCase, InvestigationError
from .tracing import TraceWriter
from .verifier import VerifierAgent


class CoordinatorAgent:
    name = "coordinator_agent"

    def __init__(
        self,
        repo: OlistRepository,
        trace: TraceWriter,
        local_model: LocalModelClient | None = None,
    ) -> None:
        self.repo = repo
        self.trace = trace
        self.customer_agent = CustomerAgent()
        self.order_product_agent = OrderProductAgent()
        self.payment_agent = PaymentAgent()
        self.delivery_agent = DeliveryAgent()
        self.policy_agent = PolicyAgent()
        self.output_builder = OutputBuilder()
        self.verifier_agent = VerifierAgent()
        self.local_model = local_model

    def investigate(self, case: dict[str, Any]) -> dict[str, Any]:
        case_id, order_id = self._validate_case(case)
        steps: list[dict[str, Any]] = []
        try:
            order = self.repo.order(order_id)
            scope = case["investigation_scope"]
            customer_msg = self.customer_agent.investigate(
                case_id, order, self.repo, bool(scope["include_customer_history"])
            )
            steps.append({
                "agent": "customer_agent",
                "status": "success",
                "related_order_count": len(customer_msg.payload["related_order_ids"]),
            })

            order_msg = self.order_product_agent.investigate(
                case_id, order, self.repo, bool(scope["include_product_context"])
            )
            steps.append({
                "agent": "order_product_agent",
                "status": "success",
                "item_count": len(order_msg.payload["items"]),
                "seller_count": len(order_msg.payload["seller_ids"]),
                "product_count": len(order_msg.payload["product_ids"]),
            })

            payment_msg = self.payment_agent.investigate(
                case_id, order_id, order_msg.payload["items"], self.repo
            )
            payment_analysis = payment_msg.payload["analysis"]
            steps.append({
                "agent": "payment_agent",
                "status": "success",
                "payment_row_count": payment_msg.payload["payment_row_count"],
                "payment_total_brl": payment_analysis["payment_total_brl"],
                "reconciled": payment_analysis["reconciled"],
            })

            delivery_msg = self.delivery_agent.investigate(
                case_id, order, order_msg.payload["items"], self.repo
            )
            delivery_analysis = delivery_msg.payload["analysis"]
            steps.append({
                "agent": "delivery_agent",
                "status": "success",
                "delivery_variance_hours": delivery_analysis[
                    "delivery_variance_hours"
                ],
                "late_handoff_seller_count": len(
                    delivery_analysis["late_handoff_seller_ids"]
                ),
            })

            facts = {
                "customer": customer_msg.payload,
                "order_product": order_msg.payload,
                "payment": payment_msg.payload,
                "delivery": delivery_msg.payload,
            }
            policy_msg = self.policy_agent.decide(case_id, facts)
            decision = policy_msg.payload
            policy_step = {
                "agent": "policy_agent",
                "status": "success",
                "primary_issue": decision["primary_issue"],
            }
            steps.append(policy_step)
            output = self.output_builder.build(case_id, facts, decision)
            self.verifier_agent.verify(case, output, self.repo)
            steps.append({"agent": "verifier_agent", "status": "passed"})
            if self.local_model is not None:
                try:
                    policy_step["explanation"] = self.local_model.generate(
                        "Giải thích ngắn gọn bằng tiếng Việt kết quả đã được xác minh: "
                        + json.dumps(
                            {
                                "case_id": case_id,
                                "primary_issue": decision["primary_issue"],
                                "responsible_parties": decision[
                                    "responsible_parties"
                                ],
                                "recommended_refund_brl": decision[
                                    "recommended_refund_brl"
                                ],
                                "resolution_actions": decision[
                                    "resolution_actions"
                                ],
                            },
                            ensure_ascii=False,
                        )
                    )
                except Exception as exc:
                    policy_step["model_warning"] = (
                        f"Optional local explanation unavailable: {type(exc).__name__}"
                    )
            self.trace.record_case(case_id, order_id, steps)
            return output
        except Exception as exc:
            steps.append({
                "agent": "coordinator_agent",
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
            })
            self.trace.record_case(case_id, order_id, steps)
            raise

    @staticmethod
    def _validate_case(case: dict[str, Any]) -> tuple[str, str]:
        try:
            validated = InputCase.model_validate(case)
        except Exception as exc:
            raise InvestigationError("Input case does not follow the required schema") from exc
        if validated.policy_version != POLICY_VERSION:
            raise InvestigationError(
                f"Unsupported policy version: {validated.policy_version}"
            )
        return validated.case_id, validated.customer_request.claimed_order_id

    @staticmethod
    def load_cases(input_dir: str | Path) -> list[tuple[Path, dict[str, Any]]]:
        paths = sorted(Path(input_dir).glob("EC_*.json"))
        if not paths:
            raise InvestigationError(f"No EC_*.json files found in {input_dir}")
        cases = []
        for path in paths:
            with path.open("r", encoding="utf-8-sig") as handle:
                cases.append((path, json.load(handle)))
        return cases
