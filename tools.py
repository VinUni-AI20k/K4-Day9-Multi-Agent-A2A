import os
import pandas as pd
from typing import List, Dict, Any

DATA_DIR = "data"

# Global DataFrames loaded lazily
_dataframes = {}

def get_df(filename: str) -> pd.DataFrame:
    global _dataframes
    if filename not in _dataframes:
        filepath = os.path.join(DATA_DIR, filename)
        _dataframes[filename] = pd.read_csv(filepath)
    return _dataframes[filename]

def get_order_data(order_id: str) -> Dict[str, Any]:
    orders_df = get_df("olist_orders_dataset.csv")
    order = orders_df[orders_df['order_id'] == order_id]
    if order.empty:
        return None
    return order.iloc[0].to_dict()

def get_customer_data(customer_id: str) -> Dict[str, Any]:
    customers_df = get_df("olist_customers_dataset.csv")
    customer = customers_df[customers_df['customer_id'] == customer_id]
    if customer.empty:
        return None
    return customer.iloc[0].to_dict()

def get_customer_orders(customer_unique_id: str) -> List[str]:
    customers_df = get_df("olist_customers_dataset.csv")
    orders_df = get_df("olist_orders_dataset.csv")
    
    # Get all customer_ids associated with this customer_unique_id
    customer_ids = customers_df[customers_df['customer_unique_id'] == customer_unique_id]['customer_id']
    
    # Get all orders that belong to these customer_ids
    customer_orders = orders_df[orders_df['customer_id'].isin(customer_ids)]
    return customer_orders['order_id'].tolist()

def get_order_items(order_id: str) -> List[Dict[str, Any]]:
    items_df = get_df("olist_order_items_dataset.csv")
    items = items_df[items_df['order_id'] == order_id]
    return items.to_dict(orient="records")

def get_order_payments(order_id: str) -> List[Dict[str, Any]]:
    payments_df = get_df("olist_order_payments_dataset.csv")
    payments = payments_df[payments_df['order_id'] == order_id]
    return payments.to_dict(orient="records")

def get_product_category(product_id: str) -> str:
    products_df = get_df("olist_products_dataset.csv")
    product = products_df[products_df['product_id'] == product_id]
    if product.empty:
        return None
    return product.iloc[0]['product_category_name']
