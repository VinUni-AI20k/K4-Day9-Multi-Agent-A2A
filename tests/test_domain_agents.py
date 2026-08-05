from types import SimpleNamespace as NS
from src.contracts import ItemRow,OrderBundle,OrderRow,PaymentRow
from src.agents.customer import CustomerAgent
from src.agents.order_product import OrderProductAgent
from src.agents.payment import PaymentAgent
from src.agents.delivery import DeliveryAgent

def bundle(items=None,payments=None,siblings=None):
 return OrderBundle(order_id='O',found=True,order=OrderRow(order_id='O',customer_id='C',order_status='delivered',order_delivered_carrier_date='2020-01-03 00:00:00',order_delivered_customer_date='2020-01-05 00:00:00',order_estimated_delivery_date='2020-01-04 00:00:00'),customer_unique_id='U',items=items or [],payments=payments or [],product_categories={x.product_id:'cat' for x in items or []},sibling_order_ids=siblings or [])

def test_customer_scope_and_limit():
 b=bundle(siblings=[str(i) for i in range(8)])
 assert CustomerAgent().run(b).related_order_ids==['0','1','2','3','4']
 hidden=CustomerAgent().run(b,False);assert hidden.related_order_ids==[] and hidden.is_repeat_customer is False

def test_payment_uses_raw_difference_for_threshold():
 items=[ItemRow(order_id='O',order_item_id=1,product_id='P',seller_id='S',shipping_limit_date='2020-01-02 00:00:00',price=.335,freight_value=.335)]
 payments=[PaymentRow(order_id='O',payment_sequential=1,payment_type='card',payment_installments=1,payment_value=.775)]
 result=PaymentAgent().run(bundle(items,payments));assert result.expected_total_brl==.67 and result.difference_brl==.1 and result.reconciled is False

def test_delivery_strict_threshold_and_seller_handoff():
 item=ItemRow(order_id='O',order_item_id=1,product_id='P',seller_id='S',shipping_limit_date='2020-01-02 00:00:00',price=1,freight_value=1)
 result=DeliveryAgent().run(bundle([item]));assert result.delivery_variance_hours==24 and result.is_late_delivery;assert result.late_handoff_seller_ids==['S']

def test_order_counts_are_before_limits():
 items=[ItemRow(order_id='O',order_item_id=i,product_id=f'P{i}',seller_id=f'S{i}',shipping_limit_date=None,price=1,freight_value=1) for i in range(1,7)]
 result=OrderProductAgent().run(bundle(items));assert result.item_count==6 and len(result.item_ids)==5 and result.seller_count==6 and len(result.seller_ids)==3
