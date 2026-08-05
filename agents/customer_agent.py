"""
Customer Agent — resolves customer identity and order history.
Input:  order_id (from claimed_order_id)
Output: customer_unique_id, related_order_ids (other orders by same customer)
"""

from agents.base_agent import BaseAgent


class CustomerAgent(BaseAgent):
    """Identifies customer and finds their order history."""

    def __init__(self, data_loader):
        super().__init__("customer_agent", data_loader)

    def process(self, context: dict) -> dict:
        order_id = context["order_id"]
        case_id = context.get("case_id", "")

        self.log_action(case_id, "lookup_customer", {"order_id": order_id})

        # Step 1: Get order to find customer_id
        order = self.data_loader.get_order(order_id)
        if not order:
            self.log_action(case_id, "error", {"message": f"Order {order_id} not found"})
            return {"customer_unique_id": None, "related_order_ids": []}

        customer_id = order.get("customer_id", "")
        self.log_action(case_id, "found_customer_id", {"customer_id": customer_id})

        # Step 2: Get customer_unique_id
        customer = self.data_loader.get_customer(customer_id)
        if not customer:
            self.log_action(case_id, "error", {"message": f"Customer {customer_id} not found"})
            return {"customer_unique_id": None, "related_order_ids": []}

        customer_unique_id = customer.get("customer_unique_id", "")
        self.log_action(case_id, "resolved_unique_id", {"customer_unique_id": customer_unique_id})

        # Step 3: Find all orders by this customer_unique_id (excluding the current one)
        all_order_ids = self.data_loader.get_order_ids_by_customer_unique_id(customer_unique_id)
        # DataLoader preserves olist_orders_dataset.csv row order. Keep that
        # stable source order instead of introducing an unrelated lexical sort.
        related_order_ids = [oid for oid in all_order_ids if oid != order_id]

        # Limit to 5 as per schema
        related_order_ids = related_order_ids[:5]

        self.log_action(case_id, "found_related_orders", {
            "count": len(related_order_ids),
            "related_order_ids": related_order_ids
        })

        return {
            "customer_unique_id": customer_unique_id,
            "related_order_ids": related_order_ids
        }
