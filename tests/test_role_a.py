import csv
from pathlib import Path

import pytest

from src.data.repository import OlistRepository
from src.domain.order_product import (
    analyze_order_product,
    build_item_id,
    build_payment_id,
)


def _write_csv(
    data_dir: Path, filename: str, fieldnames: list[str], rows: list[dict[str, str]]
) -> None:
    with (data_dir / filename).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def repo(tmp_path: Path) -> OlistRepository:
    _write_csv(
        tmp_path,
        "olist_customers_dataset.csv",
        ["customer_id", "customer_unique_id"],
        [
            {"customer_id": "customer-b", "customer_unique_id": "unique-1"},
            {"customer_id": "customer-a", "customer_unique_id": "unique-1"},
            {"customer_id": "customer-c", "customer_unique_id": "unique-2"},
        ],
    )
    _write_csv(
        tmp_path,
        "olist_orders_dataset.csv",
        ["order_id", "customer_id", "order_status"],
        [
            {
                "order_id": "order-b",
                "customer_id": "customer-b",
                "order_status": "canceled",
            },
            {
                "order_id": "order-a",
                "customer_id": "customer-a",
                "order_status": "delivered",
            },
            {
                "order_id": "order-c",
                "customer_id": "customer-c",
                "order_status": "delivered",
            },
        ],
    )
    _write_csv(
        tmp_path,
        "olist_order_items_dataset.csv",
        ["order_id", "order_item_id", "product_id", "seller_id"],
        [
            {
                "order_id": "order-b",
                "order_item_id": "2",
                "product_id": "product-2",
                "seller_id": "seller-2",
            },
            {
                "order_id": "order-b",
                "order_item_id": "1",
                "product_id": "product-1",
                "seller_id": "seller-1",
            },
        ],
    )
    _write_csv(
        tmp_path,
        "olist_order_payments_dataset.csv",
        ["order_id", "payment_sequential", "payment_type", "payment_value"],
        [
            {
                "order_id": "order-b",
                "payment_sequential": "2",
                "payment_type": "voucher",
                "payment_value": "10.00",
            },
            {
                "order_id": "order-b",
                "payment_sequential": "1",
                "payment_type": "credit_card",
                "payment_value": "20.00",
            },
        ],
    )
    _write_csv(
        tmp_path,
        "olist_products_dataset.csv",
        ["product_id", "product_category_name"],
        [
            {"product_id": "product-1", "product_category_name": "beleza"},
            {"product_id": "product-2", "product_category_name": "unknown"},
        ],
    )
    _write_csv(
        tmp_path,
        "product_category_name_translation.csv",
        ["product_category_name", "product_category_name_english"],
        [
            {
                "product_category_name": "beleza",
                "product_category_name_english": "beauty",
            }
        ],
    )
    return OlistRepository(tmp_path)


def test_repository_indexes_and_sorts_rows(repo: OlistRepository) -> None:
    assert repo.get_order("order-b")["order_status"] == "canceled"
    assert [row["order_item_id"] for row in repo.get_items("order-b")] == [
        "1",
        "2",
    ]
    assert [
        row["payment_sequential"] for row in repo.get_payments("order-b")
    ] == ["1", "2"]
    assert repo.get_customer_unique_id("customer-b") == "unique-1"
    assert repo.get_product("product-1")["product_category_name"] == "beleza"


def test_repository_related_orders_categories_and_missing_rows(
    repo: OlistRepository,
) -> None:
    assert repo.get_related_order_ids("unique-1", "order-b") == ["order-a"]
    assert repo.get_related_order_ids("missing", "order-b") == []
    assert repo.get_category_name("beleza") == "beauty"
    assert repo.get_category_name("unknown") == "unknown"
    assert repo.get_items("missing") == []
    assert repo.get_payments("missing") == []
    with pytest.raises(KeyError):
        repo.get_order("missing")
    with pytest.raises(KeyError):
        repo.get_customer("missing")
    with pytest.raises(KeyError):
        repo.get_product("missing")


def test_analyze_order_product_sorts_deduplicates_and_caps() -> None:
    order_id = "order-1"
    items = [
        {
            "order_item_id": str(item_id),
            "seller_id": f"seller-{item_id % 4}",
            "product_id": f"product-{item_id}",
        }
        for item_id in range(7, 0, -1)
    ]
    product_ids = [f"product-{item_id}" for item_id in range(1, 8)]
    category_names = [f"category-{item_id}" for item_id in range(1, 8)]

    result = analyze_order_product(order_id, items, product_ids, category_names)

    assert result["order_ids"] == [order_id]
    assert result["item_ids"] == [
        f"{order_id}:{item_id}" for item_id in range(1, 6)
    ]
    assert result["seller_ids"] == ["seller-1", "seller-2", "seller-3"]
    assert result["product_ids"] == product_ids[:5]
    assert result["category_names"] == category_names[:5]


def test_entity_id_builders() -> None:
    assert build_item_id("order-1", 2) == "order-1:2"
    assert build_payment_id("order-1", "3") == "order-1:3"
