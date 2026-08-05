"""
Data Loader — loads all Olist CSV files into memory and provides indexed lookups.
Each agent receives a reference to this shared loader so they can query their
own domain data without re-reading CSV files.
"""

import csv
import os
from collections import defaultdict


class DataLoader:
    """Loads Olist CSV data once and provides fast dictionary-based lookups."""

    def __init__(self, data_dir="data"):
        self.data_dir = data_dir
        # Primary indexes
        self._orders = {}                          # order_id -> row dict
        self._customers = {}                       # customer_id -> row dict
        self._order_items = defaultdict(list)       # order_id -> [row dict, ...]
        self._order_payments = defaultdict(list)    # order_id -> [row dict, ...]
        self._order_reviews = defaultdict(list)     # order_id -> [row dict, ...]
        self._products = {}                         # product_id -> row dict
        self._sellers = {}                          # seller_id -> row dict
        # Secondary indexes
        self._customer_unique_to_customer_ids = defaultdict(set)
        self._customer_id_to_unique = {}
        self._loaded = False

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def load_all(self):
        """Load every CSV file and build all indexes."""
        if self._loaded:
            return
        self._load_orders()
        self._load_customers()
        self._load_order_items()
        self._load_order_payments()
        self._load_products()
        self._load_sellers()
        self._load_reviews()
        self._build_customer_index()
        self._loaded = True

    def _read_csv(self, filename):
        path = os.path.join(self.data_dir, filename)
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return list(reader)

    def _load_orders(self):
        for row in self._read_csv("olist_orders_dataset.csv"):
            oid = row["order_id"].strip().strip('"')
            # Normalize all values
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            cleaned["order_id"] = oid
            self._orders[oid] = cleaned

    def _load_customers(self):
        for row in self._read_csv("olist_customers_dataset.csv"):
            cid = row["customer_id"].strip().strip('"')
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            cleaned["customer_id"] = cid
            self._customers[cid] = cleaned

    def _load_order_items(self):
        for row in self._read_csv("olist_order_items_dataset.csv"):
            oid = row["order_id"].strip().strip('"')
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            cleaned["order_id"] = oid
            self._order_items[oid].append(cleaned)

    def _load_order_payments(self):
        for row in self._read_csv("olist_order_payments_dataset.csv"):
            oid = row["order_id"].strip().strip('"')
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            cleaned["order_id"] = oid
            self._order_payments[oid].append(cleaned)

    def _load_products(self):
        for row in self._read_csv("olist_products_dataset.csv"):
            pid = row["product_id"].strip().strip('"')
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            cleaned["product_id"] = pid
            self._products[pid] = cleaned

    def _load_sellers(self):
        for row in self._read_csv("olist_sellers_dataset.csv"):
            sid = row["seller_id"].strip().strip('"')
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            cleaned["seller_id"] = sid
            self._sellers[sid] = cleaned

    def _load_reviews(self):
        for row in self._read_csv("olist_order_reviews_dataset.csv"):
            oid = row["order_id"].strip().strip('"')
            cleaned = {k: v.strip().strip('"') if v else "" for k, v in row.items()}
            self._order_reviews[oid].append(cleaned)

    def _build_customer_index(self):
        """Build customer_unique_id <-> customer_id mappings."""
        for cid, cdata in self._customers.items():
            uid = cdata.get("customer_unique_id", "")
            if uid:
                self._customer_unique_to_customer_ids[uid].add(cid)
                self._customer_id_to_unique[cid] = uid

    # ------------------------------------------------------------------
    # Public query methods
    # ------------------------------------------------------------------
    def get_order(self, order_id):
        return self._orders.get(order_id)

    def get_customer(self, customer_id):
        return self._customers.get(customer_id)

    def get_order_items(self, order_id):
        return self._order_items.get(order_id, [])

    def get_order_payments(self, order_id):
        return self._order_payments.get(order_id, [])

    def get_order_reviews(self, order_id):
        return self._order_reviews.get(order_id, [])

    def get_product(self, product_id):
        return self._products.get(product_id)

    def get_seller(self, seller_id):
        return self._sellers.get(seller_id)

    def get_customer_unique_id(self, customer_id):
        return self._customer_id_to_unique.get(customer_id)

    def get_customer_ids_by_unique(self, customer_unique_id):
        return self._customer_unique_to_customer_ids.get(customer_unique_id, set())

    def get_order_ids_by_customer_unique_id(self, customer_unique_id):
        """Return all order_ids for a customer_unique_id."""
        cids = self.get_customer_ids_by_unique(customer_unique_id)
        order_ids = []
        for oid, odata in self._orders.items():
            if odata.get("customer_id") in cids:
                order_ids.append(oid)
        return order_ids

    def all_order_ids(self):
        return list(self._orders.keys())

    def all_orders(self):
        return self._orders
