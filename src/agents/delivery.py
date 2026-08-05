from __future__ import annotations
from datetime import datetime
from ..contracts import DeliveryAnalysis,SellerHandoff
FMT='%Y-%m-%d %H:%M:%S'
def hrs(a,b): return round((datetime.strptime(a,FMT)-datetime.strptime(b,FMT)).total_seconds()/3600,2)
class DeliveryAgent:
 def run(self,bundle):
  o=bundle.order
  if not o:return DeliveryAnalysis()
  variance=hrs(o.order_delivered_customer_date,o.order_estimated_delivery_date) if o.order_delivered_customer_date and o.order_estimated_delivery_date else None
  sellers=[]
  for sid in dict.fromkeys(x.seller_id for x in bundle.items):
   limits=[x.shipping_limit_date for x in bundle.items if x.seller_id==sid and x.shipping_limit_date]; limit=min(limits) if limits else None
   handoff=hrs(o.order_delivered_carrier_date,limit) if o.order_delivered_carrier_date and limit else None
   sellers.append(SellerHandoff(seller_id=sid,shipping_limit_at=limit,handoff_variance_hours=handoff,late_handoff=handoff is not None and handoff>0))
  late=[x.seller_id for x in sellers if x.late_handoff]
  return DeliveryAnalysis(delivered_at=o.order_delivered_customer_date,estimated_delivery_at=o.order_estimated_delivery_date,carrier_handoff_at=o.order_delivered_carrier_date,delivery_variance_hours=variance,seller_handoff_analysis=sellers,late_handoff_seller_ids=late,is_late_delivery=variance is not None and variance>0)
