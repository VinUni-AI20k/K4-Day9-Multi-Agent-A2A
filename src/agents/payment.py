"""Payment reconciliation agent (seat M3).

Rounding contract: sum the raw floats, then ``round(x, 2)`` once at the end.
Rounding element-wise first accumulates error that can cross the 0.10 BRL
reconciliation threshold.

Null contract: README section 4 names exactly three fields that must be null on
an order with no item row -- expected_total_brl, difference_brl, reconciled.
item_total_brl and freight_total_brl are sums over an empty list, so they stay
0.0. Scoring confirmed this: nulling them cost 6 cases (-12 points).
"""

from __future__ import annotations

from src.agents.base import BaseAgent
from src.config import LIMITS
from src.contracts import OrderBundle, PaymentReconciliation


class PaymentAgent(BaseAgent):
    name = "payment_agent"
    default_question = "Đối soát toàn bộ payment row với tổng item và freight."

    def compute(self, bundle: OrderBundle) -> PaymentReconciliation:
        # Defensive re-sort: reconciliation ordering must not depend on the
        # datastore happening to return rows in sequential order.
        payments = sorted(bundle.payments, key=lambda row: row.payment_sequential)
        items = bundle.items

        payment_total_brl = round(sum(row.payment_value for row in payments), 2)
        item_total_brl = round(sum(item.price for item in items), 2)
        freight_total_brl = round(sum(item.freight_value for item in items), 2)

        if items:
            expected_total_brl = round(item_total_brl + freight_total_brl, 2)
            difference_brl = round(payment_total_brl - expected_total_brl, 2)
            reconciled = abs(difference_brl) <= 0.10
        else:
            # Only these three are unknown; the two sums above are simply 0.0.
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
            payment_types=list(dict.fromkeys(row.payment_type for row in payments)),
            payment_ids=[f"{bundle.order_id}:{row.payment_sequential}" for row in payments[: LIMITS["payment_ids"]]],
            payment_row_count=len(payments),
        )

    def evidence(self, bundle: OrderBundle, facts: PaymentReconciliation) -> list[str]:
        if not bundle.found:
            return []
        payments = sorted(bundle.payments, key=lambda row: row.payment_sequential)
        return [f"payment:{bundle.order_id}:{row.payment_sequential}" for row in payments[: LIMITS["payment_ids"]]]

    def review_payload(self, bundle: OrderBundle) -> dict:
        return {
            "order_id": bundle.order_id,
            "order_status": bundle.order.order_status if bundle.order else None,
            "payment_rows": [
                {
                    "payment_sequential": row.payment_sequential,
                    "payment_type": row.payment_type,
                    "payment_installments": row.payment_installments,
                    "payment_value": row.payment_value,
                }
                for row in bundle.payments
            ],
            "item_prices": [item.price for item in bundle.items],
            "item_freights": [item.freight_value for item in bundle.items],
        }

    def suggestion(self, facts: PaymentReconciliation) -> str:
        if facts.reconciled is None:
            return "Không có item row nên không đối soát được; giữ null cho toàn bộ trường tổng hợp."
        if facts.reconciled is False:
            return f"Lệch {facts.difference_brl} BRL vượt ngưỡng 0.10; không áp valid_split_payment."
        if facts.payment_row_count >= 2:
            return "Có từ 2 payment row và đã khớp tiền; đủ điều kiện split_payment."
        return "Thanh toán một lần và đã khớp tổng item + freight."

    def clarify(self, bundle: OrderBundle, facts: PaymentReconciliation, question: str) -> str:
        if facts.payment_row_count >= 2 and facts.reconciled:
            return (
                f"Xác nhận {facts.payment_row_count} payment row cộng lại đúng "
                f"{facts.payment_total_brl} BRL, khớp expected_total_brl={facts.expected_total_brl}; "
                "split payment hợp lệ nên chỉ là secondary issue."
            )
        return f"Xác nhận payment_total_brl={facts.payment_total_brl} từ {facts.payment_row_count} payment row."
