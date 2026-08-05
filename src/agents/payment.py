"""
src/agents/payment.py
Payment Agent implementation for Seat M3.
"""

from typing import Tuple, List, Optional
from src.contracts import OrderBundle, PaymentReconciliation, Handoff
from src.agents.base import BaseAgent


class PaymentAgent(BaseAgent):
    def __init__(self, agent_name: str = "payment_agent"):
        super().__init__(agent_name)

    def analyze(self, bundle: OrderBundle) -> PaymentReconciliation:
        """
        Calculates PaymentReconciliation metrics based on OrderBundle.
        Strict rounding rule: sum floating numbers first, round(x, 2) once at the end.
        """
        payments = bundle.payments or []
        items = bundle.items or []

        payment_row_count = len(payments)
        payment_ids = [f"{bundle.order_id}:{p.payment_sequential}" for p in payments[:5]]

        # Preserve order of appearance based on payment_sequential
        payment_types: List[str] = list(dict.fromkeys(p.payment_type for p in payments))

        payment_total_brl = round(sum(p.payment_value for p in payments), 2)

        if items:
            item_total_brl: Optional[float] = round(sum(item.price for item in items), 2)
            freight_total_brl: Optional[float] = round(sum(item.freight_value for item in items), 2)
            expected_total_brl: Optional[float] = round(item_total_brl + freight_total_brl, 2)
            difference_brl: Optional[float] = round(payment_total_brl - expected_total_brl, 2)
            reconciled: Optional[bool] = abs(difference_brl) <= 0.10
        else:
            # Null handling matrix when order has no item rows (775 real orders)
            item_total_brl = None
            freight_total_brl = None
            expected_total_brl = None
            difference_brl = None
            reconciled = None

        return PaymentReconciliation(
            currency="BRL",
            item_total_brl=item_total_brl,
            freight_total_brl=freight_total_brl,
            expected_total_brl=expected_total_brl,
            payment_total_brl=payment_total_brl,
            difference_brl=difference_brl,
            reconciled=reconciled,
            payment_types=payment_types,
            payment_ids=payment_ids,
            payment_row_count=payment_row_count,
        )

    def run(self, bundle: OrderBundle, question: str = "") -> Tuple[PaymentReconciliation, Handoff]:
        payload = self.analyze(bundle)

        # Evidence: payment:<oid>:<seq> for payments (up to 5)
        payments = bundle.payments or []
        evidence_ids = [f"payment:{bundle.order_id}:{p.payment_sequential}" for p in payments[:5]]

        missing_or_conflicting: List[str] = []
        if payload.reconciled is False:
            missing_or_conflicting.append(
                f"Chênh lệch thanh toán: {payload.difference_brl} BRL (vượt ngưỡng 0.10 BRL)"
            )
        elif payload.reconciled is None:
            missing_or_conflicting.append("Đơn hàng không có thông tin chi tiết mặt hàng (no item rows)")

        if payload.payment_row_count == 0:
            missing_or_conflicting.append("Đơn hàng không có lịch sử thanh toán")

        next_suggestion = "Thanh toán đã khớp (reconciled)"
        if payload.reconciled is False:
            next_suggestion = f"Kiểm tra lại phân bổ thanh toán do lệch {payload.difference_brl} BRL"
        elif payload.payment_row_count >= 2:
            next_suggestion = "Đơn hàng thanh toán nhiều phần (split payment), đã khớp tiền"

        handoff = Handoff(
            ticket_id=bundle.order_id,
            from_agent=self.agent_name,
            to_agent="policy_agent",
            question=question or "Kiểm tra và đối soát thanh toán đơn hàng",
            facts=payload.model_dump(),
            evidence_ids=evidence_ids,
            missing_or_conflicting=missing_or_conflicting,
            next_suggestion=next_suggestion,
        )

        return payload, handoff
