"""Final, fail-closed verification for submitted case JSON."""

from agents.base_agent import BaseAgent


LIMITS = {
    "order_ids": 5,
    "item_ids": 5,
    "seller_ids": 3,
    "payment_ids": 5,
    "related_order_ids": 5,
    "product_ids": 5,
    "category_names": 5,
    "seller_handoff_analysis": 3,
    "late_handoff_seller_ids": 3,
    "ranked_causes": 3,
    "responsible_parties": 3,
    "evidence_ids": 20,
    "resolution_actions": 5,
}

TOP_LEVEL_KEYS = {
    "case_id",
    "case_assessment",
    "affected_entities",
    "customer_context",
    "product_context",
    "delivery_analysis",
    "payment_reconciliation",
    "root_cause_analysis",
    "evidence_ids",
    "financial_resolution",
    "resolution_actions",
}

ROOT_CAUSES = {
    "SELLER_HANDOFF_AFTER_LIMIT",
    "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "ORDER_CANCELED_AFTER_PAYMENT",
    "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "MULTIPLE_PAYMENTS_RECONCILED",
    "DELIVERY_WITHIN_ESTIMATE",
}


class VerifierAgent(BaseAgent):
    """Checks limits, source-backed IDs, amounts, and required null handling."""

    def __init__(self, data_loader):
        super().__init__("verifier_agent", data_loader)

    def process(self, context: dict) -> dict:
        case_id = context.get("case_id", "")
        output = context.get("output", {})
        errors = []

        self.log_action(case_id, "start_verification", {})

        if not isinstance(output, dict):
            errors.append("output must be an object")
        else:
            self._validate_schema(case_id, output, errors)
            self._validate_limits(output, errors)
            self._validate_source_entities(output, errors)
            self._validate_evidence(output, errors)
            self._validate_financial_fields(output, errors)
            self._validate_no_item_nulls(output, errors)

        self.log_action(case_id, "verification_complete", {
            "valid": not errors,
            "errors_found": len(errors),
            "errors": errors,
        })

        if errors:
            raise ValueError(
                "{} verification failed: {}".format(case_id, "; ".join(errors))
            )
        return output

    @staticmethod
    def _validate_schema(case_id, output, errors):
        if set(output) != TOP_LEVEL_KEYS:
            errors.append("top-level schema keys do not match README")
        if output.get("case_id") != case_id:
            errors.append("case_id does not match input")

        assessment = output.get("case_assessment", {})
        confidence = assessment.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            errors.append("confidence must be numeric")
        elif not 0 <= confidence <= 1:
            errors.append("confidence must be in [0, 1]")
        if assessment.get("case_status") not in ("action_required", "no_action"):
            errors.append("invalid case_status")

        for section, currency in (
            ("payment_reconciliation", "BRL"),
            ("financial_resolution", "BRL"),
        ):
            if output.get(section, {}).get("currency") != currency:
                errors.append("{}.currency must be BRL".format(section))

    @staticmethod
    def _validate_limits(output, errors):
        paths = {
            "order_ids": output.get("affected_entities", {}).get("order_ids"),
            "item_ids": output.get("affected_entities", {}).get("item_ids"),
            "seller_ids": output.get("affected_entities", {}).get("seller_ids"),
            "payment_ids": output.get("affected_entities", {}).get("payment_ids"),
            "related_order_ids": output.get("customer_context", {}).get("related_order_ids"),
            "product_ids": output.get("product_context", {}).get("product_ids"),
            "category_names": output.get("product_context", {}).get("category_names"),
            "seller_handoff_analysis": output.get("delivery_analysis", {}).get("seller_handoff_analysis"),
            "late_handoff_seller_ids": output.get("delivery_analysis", {}).get("late_handoff_seller_ids"),
            "ranked_causes": output.get("root_cause_analysis", {}).get("ranked_causes"),
            "responsible_parties": output.get("root_cause_analysis", {}).get("responsible_parties"),
            "evidence_ids": output.get("evidence_ids"),
            "resolution_actions": output.get("resolution_actions"),
        }
        for name, values in paths.items():
            if not isinstance(values, list):
                errors.append("{} must be an array".format(name))
            elif len(values) > LIMITS[name]:
                errors.append("{} exceeds limit {}".format(name, LIMITS[name]))

        for name, values in paths.items():
            if isinstance(values, list):
                frozen = [_freeze(value) for value in values]
                if len(frozen) != len(set(frozen)):
                    errors.append("{} contains duplicates".format(name))

    def _validate_source_entities(self, output, errors):
        affected = output.get("affected_entities", {})
        order_ids = affected.get("order_ids", [])
        if len(order_ids) != 1 or not self.data_loader.get_order(order_ids[0]):
            errors.append("affected order must be the existing claimed order")
            return

        order_id = order_ids[0]
        source_items = {
            "{}:{}".format(order_id, row.get("order_item_id", ""))
            for row in self.data_loader.get_order_items(order_id)
        }
        source_payments = {
            "{}:{}".format(order_id, row.get("payment_sequential", ""))
            for row in self.data_loader.get_order_payments(order_id)
        }
        source_sellers = {
            row.get("seller_id", "")
            for row in self.data_loader.get_order_items(order_id)
            if row.get("seller_id", "")
        }
        source_products = {
            row.get("product_id", "")
            for row in self.data_loader.get_order_items(order_id)
            if row.get("product_id", "")
        }

        checks = (
            ("item_ids", affected.get("item_ids", []), source_items),
            ("payment_ids", affected.get("payment_ids", []), source_payments),
            ("seller_ids", affected.get("seller_ids", []), source_sellers),
            ("product_ids", output.get("product_context", {}).get("product_ids", []), source_products),
        )
        for name, submitted, source in checks:
            if any(value not in source for value in submitted):
                errors.append("{} contains an ID not linked to the order".format(name))

        related_ids = output.get("customer_context", {}).get("related_order_ids", [])
        customer_uid = output.get("customer_context", {}).get("customer_unique_id")
        valid_related = set(
            self.data_loader.get_order_ids_by_customer_unique_id(customer_uid)
        ) if customer_uid else set()
        valid_related.discard(order_id)
        if any(value not in valid_related for value in related_ids):
            errors.append("related_order_ids contains an unrelated order")

    def _validate_evidence(self, output, errors):
        evidence = output.get("evidence_ids", [])
        if not isinstance(evidence, list):
            return

        expected = []
        affected = output.get("affected_entities", {})
        for order_id in affected.get("order_ids", []):
            expected.append("order:{}".format(order_id))
        for item_id in affected.get("item_ids", []):
            expected.append("item:{}".format(item_id))
        for payment_id in affected.get("payment_ids", []):
            expected.append("payment:{}".format(payment_id))
        for party in output.get("root_cause_analysis", {}).get("responsible_parties", []):
            if party.get("party_type") == "seller":
                expected.append("seller:{}".format(party.get("party_id", "")))
        for cause in output.get("root_cause_analysis", {}).get("ranked_causes", []):
            expected.append("policy:{}".format(cause.get("cause_code", "")))

        if evidence != expected[:LIMITS["evidence_ids"]]:
            errors.append("evidence_ids is incomplete, out of order, or not source-backed")

        for evidence_id in evidence:
            if not self._evidence_exists(evidence_id, output):
                errors.append("invalid evidence ID: {}".format(evidence_id))

    def _evidence_exists(self, evidence_id, output):
        if not isinstance(evidence_id, str):
            return False
        parts = evidence_id.split(":")
        if len(parts) == 2 and parts[0] == "order":
            return self.data_loader.get_order(parts[1]) is not None
        if len(parts) == 3 and parts[0] == "item":
            return any(
                row.get("order_item_id") == parts[2]
                for row in self.data_loader.get_order_items(parts[1])
            )
        if len(parts) == 3 and parts[0] == "payment":
            return any(
                row.get("payment_sequential") == parts[2]
                for row in self.data_loader.get_order_payments(parts[1])
            )
        if len(parts) == 2 and parts[0] == "seller":
            return self.data_loader.get_seller(parts[1]) is not None
        if len(parts) == 2 and parts[0] == "policy":
            submitted_causes = {
                cause.get("cause_code")
                for cause in output.get("root_cause_analysis", {}).get("ranked_causes", [])
            }
            return parts[1] in ROOT_CAUSES and parts[1] in submitted_causes
        return False

    @staticmethod
    def _validate_financial_fields(output, errors):
        reconciliation = output.get("payment_reconciliation", {})
        money_fields = (
            "item_total_brl",
            "freight_total_brl",
            "expected_total_brl",
            "payment_total_brl",
            "difference_brl",
        )
        for field in money_fields:
            value = reconciliation.get(field)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                errors.append("{} must be numeric or null".format(field))
            elif value is not None and round(value, 2) != value:
                errors.append("{} must be rounded to two decimals".format(field))

        refund = output.get("financial_resolution", {}).get("recommended_refund_brl")
        if isinstance(refund, bool) or not isinstance(refund, (int, float)):
            errors.append("recommended_refund_brl must be numeric")
            return
        if refund < 0 or round(refund, 2) != refund:
            errors.append("recommended_refund_brl must be non-negative and rounded")

        status = output.get("case_assessment", {}).get("case_status")
        expected_status = "action_required" if refund > 0 else "no_action"
        if status != expected_status:
            errors.append("case_status does not agree with refund")

    def _validate_no_item_nulls(self, output, errors):
        order_ids = output.get("affected_entities", {}).get("order_ids", [])
        if not order_ids or self.data_loader.get_order_items(order_ids[0]):
            return
        reconciliation = output.get("payment_reconciliation", {})
        for field in (
            "item_total_brl",
            "freight_total_brl",
            "expected_total_brl",
            "difference_brl",
            "reconciled",
        ):
            if reconciliation.get(field) is not None:
                errors.append("{} must be null when the order has no items".format(field))
        for values in (
            output.get("affected_entities", {}).get("item_ids", []),
            output.get("affected_entities", {}).get("seller_ids", []),
            output.get("product_context", {}).get("product_ids", []),
            output.get("product_context", {}).get("category_names", []),
            output.get("delivery_analysis", {}).get("seller_handoff_analysis", []),
            output.get("delivery_analysis", {}).get("late_handoff_seller_ids", []),
        ):
            if values:
                errors.append("item/product/seller arrays must be empty without item rows")


def _freeze(value):
    """Return a hashable representation used only for duplicate detection."""
    if isinstance(value, dict):
        return tuple(sorted((key, _freeze(item)) for key, item in value.items()))
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value
