"""
core/data_fetcher.py
--------------------
Loads all Olist CSVs once into memory and provides a single function
to retrieve all data needed to investigate one order.

NO LLM used here — pure pandas/Python.
"""

import pandas as pd
import math
import os


class DataFetcher:
    def __init__(self, data_dir: str = "data"):
        self.data_dir = data_dir
        self._load_all()

    def _load_all(self):
        """Load all CSV files once into memory."""
        base = self.data_dir
        self.orders = pd.read_csv(f"{base}/olist_orders_dataset.csv", dtype=str)
        self.customers = pd.read_csv(f"{base}/olist_customers_dataset.csv", dtype=str)
        self.order_items = pd.read_csv(f"{base}/olist_order_items_dataset.csv", dtype=str)
        self.order_payments = pd.read_csv(f"{base}/olist_order_payments_dataset.csv", dtype=str)
        self.products = pd.read_csv(f"{base}/olist_products_dataset.csv", dtype=str)
        self.sellers = pd.read_csv(f"{base}/olist_sellers_dataset.csv", dtype=str)
        self.translations = pd.read_csv(
            f"{base}/product_category_name_translation.csv", dtype=str
        )
        # Build translation dict for O(1) lookup
        self._cat_translation = dict(
            zip(
                self.translations["product_category_name"],
                self.translations["product_category_name_english"],
            )
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def fetch_case_data(self, order_id: str) -> dict | None:
        """
        Return a structured dict with all raw data for the given order_id.
        Returns None if the order_id is not found.
        """
        # ---- Order ----
        order_rows = self.orders[self.orders["order_id"] == order_id]
        if order_rows.empty:
            return None
        order = order_rows.iloc[0].to_dict()

        # ---- Customer ----
        customer_id = order.get("customer_id", "")
        cust_rows = self.customers[self.customers["customer_id"] == customer_id]
        customer = cust_rows.iloc[0].to_dict() if not cust_rows.empty else {}
        customer_unique_id = customer.get("customer_unique_id", "")

        # ---- Related orders (same customer_unique_id, excluding current) ----
        related_order_ids: list[str] = []
        if customer_unique_id:
            same_cust_ids = self.customers[
                self.customers["customer_unique_id"] == customer_unique_id
            ]["customer_id"].tolist()
            related = self.orders[
                (self.orders["customer_id"].isin(same_cust_ids))
                & (self.orders["order_id"] != order_id)
            ]["order_id"].tolist()
            related_order_ids = related[:5]  # cap at 5

        # ---- Items ----
        items_df = self.order_items[self.order_items["order_id"] == order_id]
        items: list[dict] = items_df.to_dict("records")

        # ---- Payments ----
        payments_df = self.order_payments[
            self.order_payments["order_id"] == order_id
        ]
        payments: list[dict] = payments_df.to_dict("records")

        # ---- Products & Categories ----
        product_ids_seen: list[str] = []
        products_data: list[dict] = []
        for item in items:
            pid = item.get("product_id", "")
            if pid and pid not in product_ids_seen:
                product_ids_seen.append(pid)
                p_rows = self.products[self.products["product_id"] == pid]
                if not p_rows.empty:
                    products_data.append(p_rows.iloc[0].to_dict())

        # Unique categories (in order of first appearance), translated to English
        categories: list[str] = []
        for p in products_data:
            cat_pt = p.get("product_category_name", "")
            if cat_pt and not _is_nan(cat_pt):
                cat_en = self._cat_translation.get(cat_pt, cat_pt)
                if cat_en not in categories:
                    categories.append(cat_en)

        # Unique seller_ids (in order of appearance)
        seller_ids_seen: list[str] = []
        for item in items:
            sid = item.get("seller_id", "")
            if sid and sid not in seller_ids_seen:
                seller_ids_seen.append(sid)

        return {
            "order": order,
            "customer": customer,
            "customer_unique_id": customer_unique_id,
            "related_order_ids": related_order_ids,
            "items": items,
            "payments": payments,
            "products": products_data,
            "product_ids": product_ids_seen[:5],
            "categories": categories[:5],
            "seller_ids": seller_ids_seen[:3],
        }


# ------------------------------------------------------------------
# Helper
# ------------------------------------------------------------------

def _is_nan(val) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    if isinstance(val, str) and val.lower() in ("nan", "none", ""):
        return True
    return False
