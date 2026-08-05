from langchain_core.prompts import ChatPromptTemplate

CUSTOMER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Evaluate if the customer has repeated orders. Reply strictly with structured output."),
    ("user", "Number of related past orders: {num_related}")
])

ORDER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Evaluate order scale. Output boolean flags based on inputs."),
    ("user", "Total items: {num_items}. Total unique sellers: {num_sellers}. Total unique categories: {num_cats}.")
])

PAYMENT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Evaluate payment conditions."),
    ("user", "Number of payments: {num_payments}. Absolute difference in BRL: {abs_diff}. Is difference <= 0.10?")
])

DELIVERY_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Evaluate delivery delays."),
    ("user", "delivery_variance_hours: {delivery_var}. max_handoff_variance_hours: {max_handoff_var}.")
])

POLICY_RULES_STR = """
CORE PRINCIPLE: Do not trust the customer's initial complaint message immediately. Always verify facts by checking joined data from order, payment, and item records before determining issues or resolving.

POLICY RULES (Apply exactly in this order to find primary_issue):
1. canceled_order_paid: If order_status='canceled' AND payment_total_brl > 0. Root cause: ORDER_CANCELED_AFTER_PAYMENT. Party: platform / OLIST_PLATFORM. Refund: payment_total_brl. Action: issue_full_refund.
2. unavailable_order_paid: If order_status='unavailable' AND payment_total_brl > 0. Root cause: ORDER_UNAVAILABLE_AFTER_PAYMENT. Party: platform / OLIST_PLATFORM. Refund: payment_total_brl. Action: issue_full_refund.
3. late_delivery_seller: If delivery_late is true AND has_late_seller is true. Root cause: SELLER_HANDOFF_AFTER_LIMIT. Party: seller / [first_late_seller_id]. Refund: freight_total_brl. Actions: refund_freight, review_seller_handoff.
4. late_delivery_logistics: If delivery_late is true AND has_late_seller is false. Root cause: CARRIER_DELIVERED_AFTER_ESTIMATE. Party: logistics_provider / LOGISTICS_PROVIDER. Refund: freight_total_brl. Actions: refund_freight, review_carrier_delay.
5. valid_split_payment: If valid_split_payment is true. Root cause: MULTIPLE_PAYMENTS_RECONCILED. Party: None. Refund: 0. Action: explain_valid_split_payment.
6. unsupported_late_claim: If delivery_late is false AND reconciled is true. Root cause: DELIVERY_WITHIN_ESTIMATE. Party: None. Refund: 0. Action: reject_late_refund.

Secondary issues (Add sequentially if their boolean flag is true in the context):
1. 'multi_item_order'
2. 'multi_seller_order'
3. 'split_payment'
4. 'repeat_customer'
5. 'multiple_categories'

Supplementary Actions to APPEND after the main action (in this exact order):
- if refund > 0, append 'verify_refund_completion'
- if multi_seller_order, append 'coordinate_multi_seller_case'
- if split_payment and NOT valid_split_payment, append 'verify_payment_allocation'

Case status: 'action_required' if refund > 0 else 'no_action'.
"""

ROOT_CAUSE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are the strict Root Cause Agent. Determine the primary_issue, root_cause_code, and responsible_party ('seller', 'platform', 'logistics_provider', 'none')."),
    ("user", "Policy:\n{policy}\n\nContext:\n{context}")
])

RESOLUTION_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are the strict Resolution Agent. Determine refund_brl and case_status based on the root cause and policy."),
    ("user", "Policy:\n{policy}\n\nPrimary Issue:\n{primary_issue}\n\nContext:\n{context}")
])
