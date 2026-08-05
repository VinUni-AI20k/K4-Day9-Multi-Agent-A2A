"""
Payment Agent — collects payment rows and reconciles against item + freight.
Input:  order_id, items (from OrderProductAgent)
Output: payment reconciliation (totals, difference, reconciled flag, payment types)
"""

from agents.base_agent import BaseAgent


class PaymentAgent(BaseAgent):
    """Reconciles payments against order items and freight."""

    def __init__(self, data_loader):
        super().__init__("payment_agent", data_loader)

    def process(self, context: dict) -> dict:
        order_id = context["order_id"]
        case_id = context.get("case_id", "")
        items = context.get("items", [])

        self.log_action(case_id, "lookup_payments", {"order_id": order_id})

        # Step 1: Get all payment rows
        payments = self.data_loader.get_order_payments(order_id)
        self.log_action(case_id, "found_payments", {"count": len(payments)})

        # Step 2: Calculate payment total
        payment_total = 0.0
        payment_types_seen = set()
        payment_types_ordered = []
        payment_ids = []

        for p in payments:
            pval = float(p.get("payment_value", 0) or 0)
            payment_total += pval
            ptype = p.get("payment_type", "")
            pseq = p.get("payment_sequential", "")
            payment_ids.append(f"{order_id}:{pseq}")
            if ptype and ptype not in payment_types_seen:
                payment_types_seen.add(ptype)
                payment_types_ordered.append(ptype)

        payment_total = round(payment_total, 2)

        # Limit payment_ids to 5
        payment_ids = payment_ids[:5]

        # Step 3: Calculate expected total from items
        if not items:
            # No item rows → expected_total, difference, reconciled are null
            self.log_action(case_id, "no_items_for_reconciliation", {
                "payment_total": payment_total
            })
            return {
                "payment_ids": payment_ids,
                "payment_count": len(payments),
                "item_total_brl": None,
                "freight_total_brl": None,
                "expected_total_brl": None,
                "payment_total_brl": payment_total,
                "difference_brl": None,
                "reconciled": None,
                "payment_types": payment_types_ordered,
            }

        item_total = round(sum(it.get("price", 0) for it in items), 2)
        freight_total = round(sum(it.get("freight_value", 0) for it in items), 2)
        expected_total = round(item_total + freight_total, 2)
        difference = round(payment_total - expected_total, 2)
        reconciled = abs(difference) <= 0.10

        self.log_action(case_id, "reconciliation_complete", {
            "item_total": item_total,
            "freight_total": freight_total,
            "expected_total": expected_total,
            "payment_total": payment_total,
            "difference": difference,
            "reconciled": reconciled
        })

        return {
            "payment_ids": payment_ids,
            "payment_count": len(payments),
            "item_total_brl": item_total,
            "freight_total_brl": freight_total,
            "expected_total_brl": expected_total,
            "payment_total_brl": payment_total,
            "difference_brl": difference,
            "reconciled": reconciled,
            "payment_types": payment_types_ordered,
        }
