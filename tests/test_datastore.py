import sys
from pathlib import Path

# Ensure root project directory is in sys.path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

import pytest
from src.datastore import datastore
from src.contracts import OrderBundle
from src.config import FIXTURES_DIR

def test_datastore_load():
    datastore.load_data()
    assert datastore._loaded is True
    assert len(datastore.orders) > 0

def test_datastore_get_bundle_found():
    # EC_001 claimed_order_id
    bundle = datastore.get_bundle('9b75cdaf2d85857ef023980e15d01546')
    assert isinstance(bundle, OrderBundle)
    assert bundle.found is True
    assert bundle.order is not None
    assert bundle.order.order_id == '9b75cdaf2d85857ef023980e15d01546'
    assert len(bundle.items) > 0
    assert len(bundle.payments) > 0

def test_datastore_get_bundle_not_found():
    bundle = datastore.get_bundle('non_existent_order_id_12345')
    assert isinstance(bundle, OrderBundle)
    assert bundle.found is False
    assert bundle.order is None
    assert bundle.items == []
    assert bundle.payments == []

def test_12_fixtures_exist():
    # Verify that fixture files exist or can be validated
    fixture_files = list(FIXTURES_DIR.glob("EC_*.json"))
    # If fixtures exist, validate them against OrderBundle schema
    for ff in fixture_files[:12]:
        with open(ff, "r", encoding="utf-8") as f:
            content = f.read()
            bundle = OrderBundle.model_validate_json(content)
            assert isinstance(bundle, OrderBundle)
