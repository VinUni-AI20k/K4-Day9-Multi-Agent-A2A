"""Read Olist CSVs once and create deterministic OrderBundle objects."""
from __future__ import annotations
import csv
from collections import defaultdict
from pathlib import Path
from .contracts import ItemRow, OrderBundle, OrderRow, PaymentRow
def _none(v): return None if v is None or v == "" else v
def _f(v): return float(v or 0)
class DataStore:
 def __init__(self, data_dir="data"):
  p=Path(data_dir); self.orders={}; self.items=defaultdict(list); self.payments=defaultdict(list); self.customer_unique={}; self.customer_orders=defaultdict(list); self.categories={}
  with (p/'olist_orders_dataset.csv').open(encoding='utf-8',newline='') as f:
   for r in csv.DictReader(f):
    o=OrderRow(order_id=r['order_id'],customer_id=r['customer_id'],order_status=r['order_status'],order_purchase_timestamp=_none(r['order_purchase_timestamp']),order_approved_at=_none(r['order_approved_at']),order_delivered_carrier_date=_none(r['order_delivered_carrier_date']),order_delivered_customer_date=_none(r['order_delivered_customer_date']),order_estimated_delivery_date=_none(r['order_estimated_delivery_date'])); self.orders[o.order_id]=o
  with (p/'olist_customers_dataset.csv').open(encoding='utf-8',newline='') as f:
   for r in csv.DictReader(f): self.customer_unique[r['customer_id']]=r['customer_unique_id']
  for o in self.orders.values(): self.customer_orders[self.customer_unique.get(o.customer_id,"" )].append(o)
  for v in self.customer_orders.values(): v.sort(key=lambda x:x.order_purchase_timestamp or '')
  with (p/'olist_order_items_dataset.csv').open(encoding='utf-8',newline='') as f:
   for r in csv.DictReader(f): self.items[r['order_id']].append(ItemRow(order_id=r['order_id'],order_item_id=int(r['order_item_id']),product_id=r['product_id'],seller_id=r['seller_id'],shipping_limit_date=_none(r['shipping_limit_date']),price=_f(r['price']),freight_value=_f(r['freight_value'])))
  with (p/'olist_order_payments_dataset.csv').open(encoding='utf-8',newline='') as f:
   for r in csv.DictReader(f): self.payments[r['order_id']].append(PaymentRow(order_id=r['order_id'],payment_sequential=int(r['payment_sequential']),payment_type=r['payment_type'],payment_installments=int(r['payment_installments']),payment_value=_f(r['payment_value'])))
  with (p/'olist_products_dataset.csv').open(encoding='utf-8',newline='') as f:
   for r in csv.DictReader(f): self.categories[r['product_id']]=_none(r['product_category_name'])
  for v in self.items.values(): v.sort(key=lambda x:x.order_item_id)
  for v in self.payments.values(): v.sort(key=lambda x:x.payment_sequential)
 def get_bundle(self, order_id:str)->OrderBundle:
  o=self.orders.get(order_id)
  if not o:return OrderBundle(order_id=order_id,found=False)
  unique=self.customer_unique.get(o.customer_id); siblings=[x.order_id for x in self.customer_orders.get(unique,[]) if x.order_id!=order_id]
  items=self.items[order_id]
  return OrderBundle(order_id=order_id,found=True,order=o,customer_id=o.customer_id,customer_unique_id=unique,items=items,payments=self.payments[order_id],product_categories={x.product_id:self.categories.get(x.product_id) for x in items},sibling_order_ids=siblings)
