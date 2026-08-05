from __future__ import annotations
from ..contracts import OrderFacts
def unique(values): return list(dict.fromkeys(values))
class OrderProductAgent:
 def run(self,bundle):
  items=bundle.items; sellers=unique(x.seller_id for x in items); products=unique(x.product_id for x in items); categories=unique(c for c in (bundle.product_categories.get(x.product_id) for x in items) if c)
  return OrderFacts(order_status=bundle.order.order_status if bundle.order else None,item_ids=[f'{x.order_id}:{x.order_item_id}' for x in items[:5]],seller_ids=sellers[:3],product_ids=products[:5],category_names=categories[:5],item_count=len(items),seller_count=len(sellers),category_count=len(categories),item_total_brl=round(sum(x.price for x in items),2) if items else None,freight_total_brl=round(sum(x.freight_value for x in items),2) if items else None)
