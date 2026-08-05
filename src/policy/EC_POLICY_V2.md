# EC_POLICY_V2

The executable source of truth is `src/policy/rules.py`. Primary rules are
evaluated in order and stop at the first match: paid cancellation, paid
unavailable order, seller-caused late delivery, logistics-caused late delivery,
valid reconciled split payment, then unsupported late claim.

## Ambiguity decisions

1. Category names use the original Portuguese value.
2. Seller-late refund uses total freight for the order.
3. An undelivered order with reconciled payment falls back to `unsupported_late_claim`.
4. Delivery variance must be strictly greater than zero to be late.
5. Seller handoff variance must be strictly greater than zero to be late.
6. Add `verify_refund_completion` only when refund is positive.
7. Add `coordinate_multi_seller_case` only for `multi_seller_order`.
8. Payment types are deduplicated while preserving payment-sequence order.
9. A missing order produces an empty skeleton, confidence 0.1, no action, and no evidence.
10. Related orders are ordered by purchase timestamp ascending.

LLMs may write rationale and flag contradictions. They cannot change any
deterministic classification, monetary value, action, or confidence formula.
