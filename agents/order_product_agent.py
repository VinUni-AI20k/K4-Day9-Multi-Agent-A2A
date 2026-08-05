"""
Order & Product Agent — analyses order items, sellers, products and categories.
Input:  order_id
Output: order details, item_ids, seller_ids, product_ids, category_names,
        item rows with price/freight, seller shipping limits
"""

from agents.base_agent import BaseAgent


class OrderProductAgent(BaseAgent):
    """Extracts order items, products, sellers, and categories."""

    def __init__(self, data_loader):
        super().__init__("order_product_agent", data_loader)

    def process(self, context: dict) -> dict:
        order_id = context["order_id"]
        case_id = context.get("case_id", "")

        self.log_action(case_id, "lookup_order_items", {"order_id": order_id})

        # Step 1: Get order info
        order = self.data_loader.get_order(order_id)
        if not order:
            self.log_action(case_id, "error", {"message": f"Order {order_id} not found"})
            return self._empty_result(order_id)

        order_status = order.get("order_status", "")

        # Step 2: Get all items for this order
        items = self.data_loader.get_order_items(order_id)
        self.log_action(case_id, "found_items", {"count": len(items)})

        if not items:
            # Order exists but has no item rows
            self.log_action(case_id, "no_items", {"order_id": order_id})
            return {
                "order_id": order_id,
                "order_status": order_status,
                "order_data": order,
                "items": [],
                "item_ids": [],
                "seller_ids": [],
                "product_ids": [],
                "category_names": [],
                "seller_shipping_limits": {},
            }

        # Step 3: Extract item details
        item_ids = []
        seller_ids_seen = set()
        seller_ids_ordered = []
        product_ids_seen = set()
        product_ids_ordered = []
        category_names_seen = set()
        category_names_ordered = []
        seller_shipping_limits = {}  # seller_id -> [shipping_limit_dates]

        processed_items = []
        for item in items:
            order_item_id = item.get("order_item_id", "")
            product_id = item.get("product_id", "")
            seller_id = item.get("seller_id", "")
            shipping_limit = item.get("shipping_limit_date", "")
            price = float(item.get("price", 0) or 0)
            freight = float(item.get("freight_value", 0) or 0)

            item_ids.append(f"{order_id}:{order_item_id}")

            # Track sellers in order of appearance
            if seller_id and seller_id not in seller_ids_seen:
                seller_ids_seen.add(seller_id)
                seller_ids_ordered.append(seller_id)

            # Track shipping limits per seller
            if seller_id and shipping_limit:
                if seller_id not in seller_shipping_limits:
                    seller_shipping_limits[seller_id] = []
                seller_shipping_limits[seller_id].append(shipping_limit)

            # Track products and categories
            if product_id and product_id not in product_ids_seen:
                product_ids_seen.add(product_id)
                product_ids_ordered.append(product_id)
                # Look up category
                product = self.data_loader.get_product(product_id)
                if product:
                    cat = product.get("product_category_name", "")
                    if cat and cat not in category_names_seen:
                        category_names_seen.add(cat)
                        category_names_ordered.append(cat)

            processed_items.append({
                "order_item_id": order_item_id,
                "product_id": product_id,
                "seller_id": seller_id,
                "shipping_limit_date": shipping_limit,
                "price": price,
                "freight_value": freight,
            })

        # Apply schema limits
        item_ids = item_ids[:5]
        seller_ids_ordered = seller_ids_ordered[:3]
        product_ids_ordered = product_ids_ordered[:5]
        category_names_ordered = category_names_ordered[:5]

        self.log_action(case_id, "extracted_order_details", {
            "items": len(processed_items),
            "sellers": len(seller_ids_ordered),
            "products": len(product_ids_ordered),
            "categories": len(category_names_ordered)
        })

        return {
            "order_id": order_id,
            "order_status": order_status,
            "order_data": order,
            "items": processed_items,
            "item_ids": item_ids,
            "seller_ids": seller_ids_ordered,
            "product_ids": product_ids_ordered,
            "category_names": category_names_ordered,
            "seller_shipping_limits": seller_shipping_limits,
        }

    def _empty_result(self, order_id):
        return {
            "order_id": order_id,
            "order_status": "",
            "order_data": {},
            "items": [],
            "item_ids": [],
            "seller_ids": [],
            "product_ids": [],
            "category_names": [],
            "seller_shipping_limits": {},
        }
