"""Central configuration for the EC_POLICY_V2 pipeline."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


MODEL_NAME = "qwen3:8b"
MODEL_PARAMETER_SIZE_BILLION = 8.0
MODEL_RUNTIME_BACKEND = "ollama"
MODEL_USAGE = "Explanation/trace summary only; never policy, money, IDs or evidence"
POLICY_VERSION = "EC_POLICY_V2"
USE_LOCAL_LLM = _env_bool("USE_LOCAL_LLM", default=False)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
LOCAL_MODEL_TIMEOUT_SECONDS = float(os.getenv("LOCAL_MODEL_TIMEOUT_SECONDS", "60"))
RECONCILIATION_TOLERANCE_BRL = "0.10"
EXPECTED_CASE_COUNT = 50

CSV_FILES = {
    "orders": "orders.csv",
    "customers": "customers.csv",
    "items": "order_items.csv",
    "payments": "order_payments.csv",
    "reviews": "order_reviews.csv",
    "products": "products.csv",
    "sellers": "sellers.csv",
    "geolocation": "geolocation.csv",
    "category_translation": "product_category_translation.csv",
}

REQUIRED_COLUMNS = {
    "orders": {
        "order_id",
        "customer_id",
        "order_status",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    },
    "customers": {"customer_id", "customer_unique_id"},
    "items": {
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    },
    "payments": {
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_value",
    },
    "products": {"product_id", "product_category_name"},
    "sellers": {"seller_id"},
}

ARRAY_LIMITS = {
    "order_ids": 5,
    "item_ids": 5,
    "seller_ids": 3,
    "payment_ids": 5,
    "related_order_ids": 5,
    "product_ids": 5,
    "category_names": 5,
    "ranked_causes": 3,
    "responsible_parties": 3,
    "evidence_ids": 20,
    "resolution_actions": 5,
}
