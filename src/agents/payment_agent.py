"""Payment reconciliation specialist."""

from __future__ import annotations

from decimal import Decimal

from ..config import RECONCILIATION_TOLERANCE_BRL
from ..data_repository import OlistRepository
from ..schemas import AgentMessage, PaymentAgentResult, round_2, stable_unique


class PaymentAgent:
    name = "payment_agent"

    def investigate(
        self, case_id: str, order_id: str, items: list[dict[str, str]], repo: OlistRepository
    ) -> AgentMessage:
        payments = sorted(
            repo.payments(order_id), key=lambda row: int(row["payment_sequential"])
        )
        payment_total = sum(
            (Decimal(row["payment_value"]) for row in payments), start=Decimal("0")
        )
        item_total = sum((Decimal(row["price"]) for row in items), start=Decimal("0"))
        freight_total = sum(
            (Decimal(row["freight_value"]) for row in items), start=Decimal("0")
        )

        if items:
            expected_total = item_total + freight_total
            difference = payment_total - expected_total
            expected_value: float | None = round_2(expected_total)
            difference_value: float | None = round_2(difference)
            reconciled: bool | None = abs(difference) <= Decimal(
                RECONCILIATION_TOLERANCE_BRL
            )
        else:
            expected_value = None
            difference_value = None
            reconciled = None

        analysis = {
            "currency": "BRL",
            "item_total_brl": round_2(item_total),
            "freight_total_brl": round_2(freight_total),
            "expected_total_brl": expected_value,
            "payment_total_brl": round_2(payment_total),
            "difference_brl": difference_value,
            "reconciled": reconciled,
            "payment_types": stable_unique([row["payment_type"] for row in payments]),
        }
        result = PaymentAgentResult(
            payments=payments,
            analysis=analysis,
            payment_row_count=len(payments),
            split_payment=len(payments) >= 2,
        )
        return AgentMessage(
            case_id=case_id,
            sender=self.name,
            recipient="coordinator_agent",
            kind="payment_reconciliation",
            payload=result.model_dump(mode="python"),
        )
