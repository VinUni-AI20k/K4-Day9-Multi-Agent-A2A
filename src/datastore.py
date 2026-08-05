import pandas as pd
from typing import Dict, List, Optional
from pathlib import Path
from src.config import DATA_DIR, CATEGORY_TRANSLATE_TO_ENGLISH
from src.contracts import ItemRow, PaymentRow, OrderRow, OrderBundle

class DataStore:
    _instance: Optional['DataStore'] = None

    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = Path(data_dir)
        self.orders: Dict[str, OrderRow] = {}
        self.order_items: Dict[str, List[ItemRow]] = {}
        self.order_payments: Dict[str, List[PaymentRow]] = {}
        self.customer_id_to_unique: Dict[str, str] = {}
        self.unique_to_orders: Dict[str, List[tuple[str, str]]] = {} # unique_id -> list of (timestamp, order_id)
        self.product_categories: Dict[str, Optional[str]] = {}
        self._loaded = False

    def load_data(self) -> None:
        if self._loaded:
            return

        # 1. Product category translation (BOM encoding)
        trans_file = self.data_dir / "product_category_name_translation.csv"
        pt_to_en = {}
        if trans_file.exists():
            df_trans = pd.read_csv(trans_file, encoding="utf-8-sig")
            for _, row in df_trans.iterrows():
                pt = str(row['product_category_name']).strip() if pd.notna(row['product_category_name']) else None
                en = str(row['product_category_name_english']).strip() if pd.notna(row['product_category_name_english']) else None
                if pt and en:
                    pt_to_en[pt] = en

        # 2. Products dataset
        prod_file = self.data_dir / "olist_products_dataset.csv"
        if prod_file.exists():
            df_prod = pd.read_csv(prod_file)
            for _, row in df_prod.iterrows():
                pid = str(row['product_id'])
                cat_pt = str(row['product_category_name']) if pd.notna(row['product_category_name']) else None
                cat_val = pt_to_en.get(cat_pt, cat_pt) if (cat_pt and CATEGORY_TRANSLATE_TO_ENGLISH) else cat_pt
                self.product_categories[pid] = cat_val

        # 3. Customers dataset
        cust_file = self.data_dir / "olist_customers_dataset.csv"
        if cust_file.exists():
            df_cust = pd.read_csv(cust_file)
            for _, row in df_cust.iterrows():
                cid = str(row['customer_id'])
                uid = str(row['customer_unique_id'])
                self.customer_id_to_unique[cid] = uid

        # 4. Orders dataset
        orders_file = self.data_dir / "olist_orders_dataset.csv"
        if orders_file.exists():
            df_orders = pd.read_csv(orders_file)
            for _, row in df_orders.iterrows():
                oid = str(row['order_id'])
                cid = str(row['customer_id'])
                status = str(row['order_status']) if pd.notna(row['order_status']) else ""
                purchase_ts = str(row['order_purchase_timestamp']) if pd.notna(row['order_purchase_timestamp']) else None
                approved_at = str(row['order_approved_at']) if pd.notna(row['order_approved_at']) else None
                carrier_date = str(row['order_delivered_carrier_date']) if pd.notna(row['order_delivered_carrier_date']) else None
                customer_date = str(row['order_delivered_customer_date']) if pd.notna(row['order_delivered_customer_date']) else None
                est_date = str(row['order_estimated_delivery_date']) if pd.notna(row['order_estimated_delivery_date']) else None

                order_row = OrderRow(
                    order_id=oid,
                    customer_id=cid,
                    order_status=status,
                    order_purchase_timestamp=purchase_ts,
                    order_approved_at=approved_at,
                    order_delivered_carrier_date=carrier_date,
                    order_delivered_customer_date=customer_date,
                    order_estimated_delivery_date=est_date
                )
                self.orders[oid] = order_row

                # Link unique_id -> orders
                uid = self.customer_id_to_unique.get(cid)
                if uid:
                    if uid not in self.unique_to_orders:
                        self.unique_to_orders[uid] = []
                    # Keep timestamp string for sorting
                    ts_val = purchase_ts if purchase_ts else ""
                    self.unique_to_orders[uid].append((ts_val, oid))

        # Sort sibling orders by purchase_timestamp ASC
        for uid in self.unique_to_orders:
            self.unique_to_orders[uid].sort(key=lambda x: x[0])

        # 5. Order items dataset
        items_file = self.data_dir / "olist_order_items_dataset.csv"
        if items_file.exists():
            df_items = pd.read_csv(items_file)
            for _, row in df_items.iterrows():
                oid = str(row['order_id'])
                item_row = ItemRow(
                    order_id=oid,
                    order_item_id=int(row['order_item_id']),
                    product_id=str(row['product_id']),
                    seller_id=str(row['seller_id']),
                    shipping_limit_date=str(row['shipping_limit_date']),
                    price=float(row['price']),
                    freight_value=float(row['freight_value'])
                )
                if oid not in self.order_items:
                    self.order_items[oid] = []
                self.order_items[oid].append(item_row)

        # Sort items by order_item_id ASC
        for oid in self.order_items:
            self.order_items[oid].sort(key=lambda x: x.order_item_id)

        # 6. Order payments dataset
        payments_file = self.data_dir / "olist_order_payments_dataset.csv"
        if payments_file.exists():
            df_pay = pd.read_csv(payments_file)
            for _, row in df_pay.iterrows():
                oid = str(row['order_id'])
                pay_row = PaymentRow(
                    order_id=oid,
                    payment_sequential=int(row['payment_sequential']),
                    payment_type=str(row['payment_type']),
                    payment_installments=int(row['payment_installments']),
                    payment_value=float(row['payment_value'])
                )
                if oid not in self.order_payments:
                    self.order_payments[oid] = []
                self.order_payments[oid].append(pay_row)

        # Sort payments by payment_sequential ASC
        for oid in self.order_payments:
            self.order_payments[oid].sort(key=lambda x: x.payment_sequential)

        self._loaded = True

    def get_bundle(self, order_id: str) -> OrderBundle:
        """Lay OrderBundle theo order_id voi độ phức tạp O(1)"""
        if not self._loaded:
            self.load_data()

        if order_id not in self.orders:
            return OrderBundle(
                order_id=order_id,
                found=False,
                order=None,
                customer_id=None,
                customer_unique_id=None,
                items=[],
                payments=[],
                product_categories={},
                sibling_order_ids=[]
            )

        order_row = self.orders[order_id]
        cid = order_row.customer_id
        uid = self.customer_id_to_unique.get(cid)

        items = self.order_items.get(order_id, [])
        payments = self.order_payments.get(order_id, [])

        # Gather product categories
        prod_cats = {}
        for item in items:
            prod_cats[item.product_id] = self.product_categories.get(item.product_id)

        # Gather sibling_order_ids (excluding current order_id, sorted by timestamp ASC)
        sibling_ids = []
        if uid and uid in self.unique_to_orders:
            sibling_ids = [oid for _, oid in self.unique_to_orders[uid] if oid != order_id]

        return OrderBundle(
            order_id=order_id,
            found=True,
            order=order_row,
            customer_id=cid,
            customer_unique_id=uid,
            items=items,
            payments=payments,
            product_categories=prod_cats,
            sibling_order_ids=sibling_ids
        )

# Global datastore singleton helper
datastore = DataStore()
