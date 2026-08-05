import re
from typing import Any
from pydantic import ValidationError
from src.contracts import CaseOutput, CaseState, EVIDENCE_ID_PATTERN

def run_verifier(state: CaseState) -> dict:
    errors = []
    output = state.get("final_output", {})
    bundle = state.get("bundle")

    if not bundle:
        return {"verifier_errors": ["MISSING_BUNDLE"]}

    if isinstance(output, CaseOutput):
        out_dict = output.model_dump()
    else:
        out_dict = output

    # G1 Schema
    try:
        if isinstance(output, dict):
            CaseOutput.model_validate(out_dict)
    except ValidationError:
        errors.append("G1_SCHEMA_VALIDATION_ERROR")
        
    for block in ["case_id", "case_assessment", "affected_entities", "customer_context", "product_context", "delivery_analysis", "payment_reconciliation", "root_cause_analysis", "evidence_ids", "financial_resolution", "resolution_actions"]:
        if block not in out_dict:
            errors.append(f"G1_SCHEMA_MISSING_{block.upper()}")

    # G2 Enum
    valid_primary_issues = {"canceled_order_paid", "unavailable_order_paid", "late_delivery_seller", "late_delivery_logistics", "valid_split_payment", "unsupported_late_claim"}
    valid_secondary_issues = {"multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories"}
    valid_case_statuses = {"action_required", "no_action"}
    valid_cause_codes = {"SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE", "ORDER_CANCELED_AFTER_PAYMENT", "ORDER_UNAVAILABLE_AFTER_PAYMENT", "MULTIPLE_PAYMENTS_RECONCILED", "DELIVERY_WITHIN_ESTIMATE"}
    valid_party_types = {"platform", "seller", "logistics_provider"}
    valid_actions = {"issue_full_refund", "refund_freight", "explain_valid_split_payment", "reject_late_refund", "review_seller_handoff", "review_carrier_delay", "verify_refund_completion", "coordinate_multi_seller_case", "verify_payment_allocation"}

    ca = out_dict.get("case_assessment", {})
    pi = ca.get("primary_issue")
    if pi and pi not in valid_primary_issues:
        errors.append(f"G2_ENUM_PRIMARY_ISSUE_{pi}")
    
    for si in ca.get("secondary_issues", []):
        if si not in valid_secondary_issues:
            errors.append(f"G2_ENUM_SECONDARY_ISSUE_{si}")
            
    cs = ca.get("case_status")
    if cs and cs not in valid_case_statuses:
        errors.append(f"G2_ENUM_CASE_STATUS_{cs}")
        
    rca = out_dict.get("root_cause_analysis", {})
    for rc in rca.get("ranked_causes", []):
        cc = rc.get("cause_code")
        if cc and cc not in valid_cause_codes:
            errors.append(f"G2_ENUM_CAUSE_CODE_{cc}")
            
    for rp in rca.get("responsible_parties", []):
        pt = rp.get("party_type")
        if pt and pt not in valid_party_types:
            errors.append(f"G2_ENUM_PARTY_TYPE_{pt}")
            
    for act in out_dict.get("resolution_actions", []):
        if act not in valid_actions:
            errors.append(f"G2_ENUM_RESOLUTION_ACTION_{act}")

    # G3 Array Limit
    ae = out_dict.get("affected_entities", {})
    if len(ae.get("order_ids", [])) > 5: errors.append("G3_ARRAY_LIMIT_ORDER_IDS")
    if len(ae.get("item_ids", [])) > 5: errors.append("G3_ARRAY_LIMIT_ITEM_IDS")
    if len(ae.get("seller_ids", [])) > 3: errors.append("G3_ARRAY_LIMIT_SELLER_IDS")
    if len(ae.get("payment_ids", [])) > 5: errors.append("G3_ARRAY_LIMIT_PAYMENT_IDS")
    
    ccx = out_dict.get("customer_context", {})
    if len(ccx.get("related_order_ids", [])) > 5: errors.append("G3_ARRAY_LIMIT_RELATED_ORDER_IDS")
    
    px = out_dict.get("product_context", {})
    if len(px.get("product_ids", [])) > 5: errors.append("G3_ARRAY_LIMIT_PRODUCT_IDS")
    if len(px.get("category_names", [])) > 5: errors.append("G3_ARRAY_LIMIT_CATEGORY_NAMES")
    
    if len(rca.get("ranked_causes", [])) > 3: errors.append("G3_ARRAY_LIMIT_RANKED_CAUSES")
    if len(rca.get("responsible_parties", [])) > 3: errors.append("G3_ARRAY_LIMIT_RESPONSIBLE_PARTIES")
    
    eids = out_dict.get("evidence_ids", [])
    if len(eids) > 20: errors.append("G3_ARRAY_LIMIT_EVIDENCE_IDS")
    
    if len(out_dict.get("resolution_actions", [])) > 5: errors.append("G3_ARRAY_LIMIT_RESOLUTION_ACTIONS")

    # G4 Evidence Exists
    bundle_items = getattr(bundle, "items", [])
    if not isinstance(bundle_items, list):
        bundle_items = bundle.get("items", [])
        bundle_order_id = bundle.get("order_id")
        bundle_payments = bundle.get("payments", [])
    else:
        bundle_order_id = getattr(bundle, "order_id", None)
        bundle_payments = getattr(bundle, "payments", [])

    for eid in eids:
        parts = str(eid).split(":")
        domain = parts[0]
        found = False
        if domain == "order" and len(parts) == 2:
            if parts[1] == str(bundle_order_id):
                found = True
        elif domain == "item" and len(parts) == 3:
            for item in bundle_items:
                i_oid = str(item.get("order_id") if isinstance(item, dict) else getattr(item, "order_id", ""))
                i_seq = str(item.get("order_item_id") if isinstance(item, dict) else getattr(item, "order_item_id", ""))
                if i_oid == parts[1] and i_seq == parts[2]:
                    found = True
                    break
        elif domain == "payment" and len(parts) == 3:
            for pay in bundle_payments:
                p_oid = str(pay.get("order_id") if isinstance(pay, dict) else getattr(pay, "order_id", ""))
                p_seq = str(pay.get("payment_sequential") if isinstance(pay, dict) else getattr(pay, "payment_sequential", ""))
                if p_oid == parts[1] and p_seq == parts[2]:
                    found = True
                    break
        elif domain == "seller" and len(parts) == 2:
            for item in bundle_items:
                i_sid = str(item.get("seller_id") if isinstance(item, dict) else getattr(item, "seller_id", ""))
                if i_sid == parts[1]:
                    found = True
                    break
        elif domain == "policy" and len(parts) == 2:
            if parts[1] in valid_cause_codes:
                found = True
        
        if not found:
            errors.append(f"G4_EVIDENCE_NOT_FOUND_{eid}")

    # G5 Evidence Format
    pattern = re.compile(EVIDENCE_ID_PATTERN)
    for eid in eids:
        if not pattern.match(str(eid)):
            errors.append(f"G5_EVIDENCE_FORMAT_{eid}")

    # G6 Rounding
    def check_rounding(val, field):
        if isinstance(val, (float, int)):
            if round(float(val), 2) != float(val):
                errors.append(f"G6_ROUNDING_{field}")

    conf = ca.get("confidence")
    if conf is not None: check_rounding(conf, "CONFIDENCE")

    da = out_dict.get("delivery_analysis", {})
    if da.get("delivery_variance_hours") is not None: check_rounding(da.get("delivery_variance_hours"), "DELIVERY_VARIANCE_HOURS")
    for sho in da.get("seller_handoff_analysis", []):
        if sho.get("handoff_variance_hours") is not None: check_rounding(sho.get("handoff_variance_hours"), "HANDOFF_VARIANCE_HOURS")

    pr = out_dict.get("payment_reconciliation", {})
    if pr.get("item_total_brl") is not None: check_rounding(pr.get("item_total_brl"), "ITEM_TOTAL_BRL")
    if pr.get("freight_total_brl") is not None: check_rounding(pr.get("freight_total_brl"), "FREIGHT_TOTAL_BRL")
    if pr.get("expected_total_brl") is not None: check_rounding(pr.get("expected_total_brl"), "EXPECTED_TOTAL_BRL")
    if pr.get("payment_total_brl") is not None: check_rounding(pr.get("payment_total_brl"), "PAYMENT_TOTAL_BRL")
    if pr.get("difference_brl") is not None: check_rounding(pr.get("difference_brl"), "DIFFERENCE_BRL")

    fr = out_dict.get("financial_resolution", {})
    if fr.get("recommended_refund_brl") is not None: check_rounding(fr.get("recommended_refund_brl"), "RECOMMENDED_REFUND_BRL")

    # G7 Null Consistency
    has_items = len(bundle_items) > 0
    if not has_items:
        if pr.get("item_total_brl") is not None: errors.append("G7_NULL_MISMATCH_ITEM_TOTAL_BRL")
        if pr.get("freight_total_brl") is not None: errors.append("G7_NULL_MISMATCH_FREIGHT_TOTAL_BRL")
        if pr.get("expected_total_brl") is not None: errors.append("G7_NULL_MISMATCH_EXPECTED_TOTAL_BRL")
        if pr.get("difference_brl") is not None: errors.append("G7_NULL_MISMATCH_DIFFERENCE_BRL")
        if pr.get("reconciled") is not None: errors.append("G7_NULL_MISMATCH_RECONCILED")
    else:
        if pr.get("item_total_brl") is None: errors.append("G7_NULL_MISMATCH_ITEM_TOTAL_BRL")
        if pr.get("freight_total_brl") is None: errors.append("G7_NULL_MISMATCH_FREIGHT_TOTAL_BRL")
        if pr.get("expected_total_brl") is None: errors.append("G7_NULL_MISMATCH_EXPECTED_TOTAL_BRL")
        if pr.get("difference_brl") is None: errors.append("G7_NULL_MISMATCH_DIFFERENCE_BRL")
        if pr.get("reconciled") is None: errors.append("G7_NULL_MISMATCH_RECONCILED")

    # G8 Cross-field
    c_status = ca.get("case_status")
    refund = fr.get("recommended_refund_brl")
    if refund is None:
        refund = 0
    is_action = (c_status == "action_required")
    is_refund = (float(refund) > 0)
    if is_action != is_refund:
        errors.append("G8_STATUS_REFUND_MISMATCH")
        
    if conf is not None and not (0 <= float(conf) <= 1):
        errors.append("G8_CONFIDENCE_RANGE")
        
    aff_orders = ae.get("order_ids", [])
    rel_orders = ccx.get("related_order_ids", [])
    for ro in rel_orders:
        if ro in aff_orders:
            errors.append("G8_HISTORY_IN_AFFECTED")
            break

    # G9 Ordering
    sec_issues = ca.get("secondary_issues", [])
    expected_order = ["multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories"]
    filtered_expected = [x for x in expected_order if x in sec_issues]
    if sec_issues != filtered_expected:
        errors.append("G9_ORDER_SECONDARY")
        
    ranked_causes = rca.get("ranked_causes", [])
    for i, rc in enumerate(ranked_causes):
        if rc.get("rank") != i + 1:
            errors.append("G9_RANK_SEQUENCE")
            break

    def check_timestamp(val, field):
        if val is not None:
            if not re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", str(val)):
                errors.append(f"G9_TIMESTAMP_FORMAT_{field}")

    check_timestamp(da.get("delivered_at"), "DELIVERED_AT")
    check_timestamp(da.get("estimated_delivery_at"), "ESTIMATED_DELIVERY_AT")
    check_timestamp(da.get("carrier_handoff_at"), "CARRIER_HANDOFF_AT")
    for sho in da.get("seller_handoff_analysis", []):
        check_timestamp(sho.get("shipping_limit_at"), "SHIPPING_LIMIT_AT")

    # return unique and ordered errors to prevent duplicates while preserving order
    return {"verifier_errors": list(dict.fromkeys(errors))}
