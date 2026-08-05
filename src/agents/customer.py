from __future__ import annotations
from ..contracts import CustomerContext
class CustomerAgent:
 def run(self,bundle, include_history=True):
  related=bundle.sibling_order_ids[:5] if include_history else []
  return CustomerContext(customer_unique_id=bundle.customer_unique_id,related_order_ids=related,is_repeat_customer=include_history and bool(bundle.sibling_order_ids))
