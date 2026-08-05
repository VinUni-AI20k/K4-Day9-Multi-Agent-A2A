"""
Policy Agent — applies EC_POLICY_V2 business rules.
Determines: primary issue, secondary issues, root cause, responsible parties,
            recommended refund, case status, and resolution actions.

Priority order for primary issues:
  1. canceled_order_paid
  2. unavailable_order_paid
  3. late_delivery_seller
  4. late_delivery_logistics
  5. valid_split_payment
  6. unsupported_late_claim
"""

from agents.base_agent import BaseAgent


# Mapping: primary issue -> root cause code
PRIMARY_TO_ROOT_CAUSE = {
    "canceled_order_paid": "ORDER_CANCELED_AFTER_PAYMENT",
    "unavailable_order_paid": "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "late_delivery_seller": "SELLER_HANDOFF_AFTER_LIMIT",
    "late_delivery_logistics": "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "valid_split_payment": "MULTIPLE_PAYMENTS_RECONCILED",
    "unsupported_late_claim": "DELIVERY_WITHIN_ESTIMATE",
}

# Mapping: primary issue -> main action
PRIMARY_TO_ACTION = {
    "canceled_order_paid": "issue_full_refund",
    "unavailable_order_paid": "issue_full_refund",
    "late_delivery_seller": "refund_freight",
    "late_delivery_logistics": "refund_freight",
    "valid_split_payment": "explain_valid_split_payment",
    "unsupported_late_claim": "reject_late_refund",
}


class PolicyAgent(BaseAgent):
    """Applies EC_POLICY_V2 to determine issue taxonomy, responsibility, and actions."""

    def __init__(self, data_loader):
        super().__init__("policy_agent", data_loader)

    def process(self, context: dict) -> dict:
        case_id = context.get("case_id", "")
        order_status = context.get("order_status", "")
        payment_result = context.get("payment_result", {})
        delivery_result = context.get("delivery_result", {})
        order_product_result = context.get("order_product_result", {})

        self.log_action(case_id, "apply_policy", {"order_status": order_status})

        items = order_product_result.get("items", [])
        seller_ids = order_product_result.get("seller_ids", [])
        category_names = order_product_result.get("category_names", [])

        payment_total = payment_result.get("payment_total_brl", 0) or 0
        payment_count = payment_result.get("payment_count", 0)
        freight_total = payment_result.get("freight_total_brl", 0) or 0
        reconciled = payment_result.get("reconciled")

        delivery_variance = delivery_result.get("delivery_variance_hours")
        late_handoff_seller_ids = delivery_result.get("late_handoff_seller_ids", [])

        # --- Determine primary issue (priority order) ---
        primary_issue = self._determine_primary_issue(
            order_status, payment_total, delivery_variance,
            late_handoff_seller_ids, payment_count, reconciled
        )

        self.log_action(case_id, "primary_issue_determined", {"primary_issue": primary_issue})

        # --- Determine secondary issues (in order) ---
        secondary_issues = self._determine_secondary_issues(
            items, seller_ids, payment_count,
            context.get("customer_result", {}),
            category_names
        )

        self.log_action(case_id, "secondary_issues_determined", {"secondary_issues": secondary_issues})

        # --- Root cause ---
        root_cause_code = PRIMARY_TO_ROOT_CAUSE.get(primary_issue, "")
        ranked_causes = [{"cause_code": root_cause_code, "rank": 1}] if root_cause_code else []

        # --- Responsible parties ---
        responsible_parties = self._determine_responsible_parties(
            primary_issue, late_handoff_seller_ids
        )

        # --- Financial resolution ---
        refund = self._calculate_refund(primary_issue, payment_total, freight_total)

        # --- Case status ---
        case_status = "action_required" if refund > 0 else "no_action"

        # --- Confidence ---
        confidence = self._calculate_confidence(primary_issue, reconciled, delivery_variance)

        # --- Resolution actions ---
        actions = self._determine_actions(
            primary_issue, secondary_issues, late_handoff_seller_ids, refund
        )

        self.log_action(case_id, "policy_resolution_complete", {
            "primary_issue": primary_issue,
            "case_status": case_status,
            "refund": refund,
            "actions": actions
        })

        return {
            "primary_issue": primary_issue,
            "secondary_issues": secondary_issues,
            "case_status": case_status,
            "confidence": confidence,
            "ranked_causes": ranked_causes,
            "responsible_parties": responsible_parties,
            "recommended_refund_brl": refund,
            "resolution_actions": actions,
        }

    def _determine_primary_issue(self, order_status, payment_total,
                                  delivery_variance, late_handoff_seller_ids,
                                  payment_count, reconciled):
        """Check conditions in priority order and return first match."""

        # 1. canceled_order_paid
        if order_status == "canceled" and payment_total > 0:
            return "canceled_order_paid"

        # 2. unavailable_order_paid
        if order_status == "unavailable" and payment_total > 0:
            return "unavailable_order_paid"

        # 3. late_delivery_seller
        if (delivery_variance is not None and delivery_variance > 0
                and len(late_handoff_seller_ids) > 0):
            return "late_delivery_seller"

        # 4. late_delivery_logistics
        if (delivery_variance is not None and delivery_variance > 0
                and len(late_handoff_seller_ids) == 0):
            return "late_delivery_logistics"

        # 5. valid_split_payment
        if payment_count >= 2 and reconciled is True:
            return "valid_split_payment"

        # 6. unsupported_late_claim (fallback for on-time delivered orders)
        if (delivery_variance is None or delivery_variance <= 0) and reconciled is not False:
            return "unsupported_late_claim"

        # Fallback
        return "unsupported_late_claim"

    def _determine_secondary_issues(self, items, seller_ids, payment_count,
                                     customer_result, category_names):
        """Check secondary issue conditions in the specified order."""
        secondary = []

        # 1. multi_item_order: >= 2 item rows
        if len(items) >= 2:
            secondary.append("multi_item_order")

        # 2. multi_seller_order: >= 2 different sellers
        all_sellers = set()
        for item in items:
            sid = item.get("seller_id", "")
            if sid:
                all_sellers.add(sid)
        if len(all_sellers) >= 2:
            secondary.append("multi_seller_order")

        # 3. split_payment: >= 2 payment rows
        if payment_count >= 2:
            secondary.append("split_payment")

        # 4. repeat_customer: same customer_unique_id has other orders
        related = customer_result.get("related_order_ids", [])
        if len(related) > 0:
            secondary.append("repeat_customer")

        # 5. multiple_categories: >= 2 different categories
        if len(category_names) >= 2:
            secondary.append("multiple_categories")

        return secondary

    def _determine_responsible_parties(self, primary_issue, late_handoff_seller_ids):
        """Determine who is responsible based on primary issue."""
        parties = []

        if primary_issue in ("canceled_order_paid", "unavailable_order_paid"):
            parties.append({"party_type": "platform", "party_id": "OLIST_PLATFORM"})

        elif primary_issue == "late_delivery_seller":
            for sid in late_handoff_seller_ids[:3]:  # max 3
                parties.append({"party_type": "seller", "party_id": sid})

        elif primary_issue == "late_delivery_logistics":
            parties.append({"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"})

        # valid_split_payment and unsupported_late_claim: no responsible party

        return parties

    def _calculate_refund(self, primary_issue, payment_total, freight_total):
        """Calculate recommended refund based on primary issue."""
        if primary_issue in ("canceled_order_paid", "unavailable_order_paid"):
            return round(payment_total, 2)
        elif primary_issue in ("late_delivery_seller", "late_delivery_logistics"):
            return round(freight_total, 2)
        else:
            return 0.0

    def _calculate_confidence(self, primary_issue, reconciled, delivery_variance):
        """Heuristic confidence based on data completeness."""
        conf = 0.95
        if reconciled is None:
            conf -= 0.05
        if delivery_variance is None and primary_issue in (
            "late_delivery_seller", "late_delivery_logistics",
            "unsupported_late_claim"
        ):
            conf -= 0.05
        return round(conf, 2)

    def _determine_actions(self, primary_issue, secondary_issues,
                           late_handoff_seller_ids, refund):
        """Build resolution actions list in the specified order."""
        actions = []

        # Main action
        main_action = PRIMARY_TO_ACTION.get(primary_issue, "")
        if main_action:
            actions.append(main_action)

        # Additional actions in order:
        # 1. review_seller_handoff OR review_carrier_delay
        if primary_issue == "late_delivery_seller":
            actions.append("review_seller_handoff")
        elif primary_issue == "late_delivery_logistics":
            actions.append("review_carrier_delay")

        # 2. verify_refund_completion (when refund > 0)
        if refund > 0:
            actions.append("verify_refund_completion")

        # 3. coordinate_multi_seller_case
        if "multi_seller_order" in secondary_issues:
            actions.append("coordinate_multi_seller_case")

        # 4. verify_payment_allocation (NOT when primary is valid_split_payment)
        if "split_payment" in secondary_issues and primary_issue != "valid_split_payment":
            actions.append("verify_payment_allocation")

        # Limit to 5 actions
        return actions[:5]
