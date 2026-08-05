from __future__ import annotations
from ..contracts import PaymentReconciliation
class PaymentAgent:
 def run(self,bundle, order_facts=None):
  rows=bundle.payments; raw_total=sum(x.payment_value for x in rows); total=round(raw_total,2); types=list(dict.fromkeys(x.payment_type for x in rows))
  if not bundle.items:return PaymentReconciliation(payment_total_brl=total,payment_types=types,payment_ids=[f'{x.order_id}:{x.payment_sequential}' for x in rows[:5]],payment_row_count=len(rows))
  # Payment owns its arithmetic so it can run in coordinator fan-out.
  raw_item=sum(x.price for x in bundle.items); raw_freight=sum(x.freight_value for x in bundle.items); raw_expected=raw_item+raw_freight; raw_diff=raw_total-raw_expected
  item=round(raw_item,2); freight=round(raw_freight,2); expected=round(raw_expected,2); diff=round(raw_diff,2)
  return PaymentReconciliation(item_total_brl=item,freight_total_brl=freight,expected_total_brl=expected,payment_total_brl=total,difference_brl=diff,reconciled=abs(raw_diff)<=.10,payment_types=types,payment_ids=[f'{x.order_id}:{x.payment_sequential}' for x in rows[:5]],payment_row_count=len(rows))
