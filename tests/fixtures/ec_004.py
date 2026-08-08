"""
Fixture for integration tests — case EC_004.

Primary issue (expected): canceled_order_paid
Secondary (expected): multi_item_order
Order ID: 5d9c5817e278892b7498d90bfa28ade8
"""

CASE_ID = "EC_004"
ORDER_ID = "5d9c5817e278892b7498d90bfa28ade8"

EXPECTED_PRIMARY = "canceled_order_paid"
EXPECTED_SECONDARY = ["multi_item_order"]
EXPECTED_CASE_STATUS = "action_required"
EXPECTED_ROOT_CAUSE = "ORDER_CANCELED_AFTER_PAYMENT"
EXPECTED_MAIN_ACTION = "issue_full_refund"
