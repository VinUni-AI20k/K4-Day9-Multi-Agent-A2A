#!/usr/bin/env python3
import sys
import os
import json
import csv
import re
from pathlib import Path

def main():
    output_dir = sys.argv[1] if len(sys.argv) > 1 else 'output/'
    data_dir = 'data/'
    
    out_path = Path(output_dir)
    if not out_path.exists():
        print(f"Directory {output_dir} not found.")
        sys.exit(1)

    print("Loading datasets...")
    order_items = set()
    order_payments = set()
    orders = set()
    sellers = set()
    
    # Load order items
    try:
        with open(os.path.join(data_dir, 'olist_order_items_dataset.csv'), 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                order_items.add(f"{row['order_id']}:{row['order_item_id']}")
    except FileNotFoundError:
        print("Warning: order_items CSV not found.")
        
    # Load payments
    try:
        with open(os.path.join(data_dir, 'olist_order_payments_dataset.csv'), 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                order_payments.add(f"{row['order_id']}:{row['payment_sequential']}")
    except FileNotFoundError:
        print("Warning: payments CSV not found.")

    # Load orders
    try:
        with open(os.path.join(data_dir, 'olist_orders_dataset.csv'), 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                orders.add(row['order_id'])
    except FileNotFoundError:
        print("Warning: orders CSV not found.")
        
    # Load sellers
    try:
        with open(os.path.join(data_dir, 'olist_sellers_dataset.csv'), 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                sellers.add(row['seller_id'])
    except FileNotFoundError:
        print("Warning: sellers CSV not found.")

    PRIMARY_ISSUES = {"canceled_order_paid", "unavailable_order_paid", "late_delivery_seller", "late_delivery_logistics", "valid_split_payment", "unsupported_late_claim"}
    SECONDARY_ISSUES = {"multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories"}
    CASE_STATUSES = {"action_required", "no_action"}
    CAUSE_CODES = {"SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE", "ORDER_CANCELED_AFTER_PAYMENT", "ORDER_UNAVAILABLE_AFTER_PAYMENT", "MULTIPLE_PAYMENTS_RECONCILED", "DELIVERY_WITHIN_ESTIMATE"}
    PARTY_TYPES = {"platform", "seller", "logistics_provider"}
    ACTIONS = {"issue_full_refund", "refund_freight", "explain_valid_split_payment", "reject_late_refund", "review_seller_handoff", "review_carrier_delay", "verify_refund_completion", "coordinate_multi_seller_case", "verify_payment_allocation"}

    EVIDENCE_PATTERN = re.compile(
        r"^(?:"
        r"order:[^:\s]+|"
        r"item:[^:\s]+:\d+|"
        r"payment:[^:\s]+:\d+|"
        r"seller:[^:\s]+|"
        r"policy:(?:SELLER_HANDOFF_AFTER_LIMIT|CARRIER_DELIVERED_AFTER_ESTIMATE|"
        r"ORDER_CANCELED_AFTER_PAYMENT|ORDER_UNAVAILABLE_AFTER_PAYMENT|"
        r"MULTIPLE_PAYMENTS_RECONCILED|DELIVERY_WITHIN_ESTIMATE)"
        r")$"
    )

    REQUIRED_BLOCKS = {
        "case_id", "case_assessment", "affected_entities", "customer_context",
        "product_context", "delivery_analysis", "payment_reconciliation",
        "root_cause_analysis", "evidence_ids", "financial_resolution",
        "resolution_actions"
    }

    pass_count = 0
    total = 50
    results = []

    for i in range(1, total + 1):
        filename = f"EC_{i:03d}.json"
        filepath = out_path / filename
        if not filepath.exists():
            results.append((filename, "FAIL", "File not found"))
            continue
        
        errors = []
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except json.JSONDecodeError:
            results.append((filename, "FAIL", "Invalid JSON"))
            continue

        # G1: Schema check
        missing = REQUIRED_BLOCKS - set(data.keys())
        if missing:
            errors.append(f"G1: Missing blocks: {missing}")

        # Ensure we can proceed if basics are there
        if not missing:
            # G2: Enum check
            ca = data.get("case_assessment", {})
            if ca.get("primary_issue") not in PRIMARY_ISSUES:
                errors.append(f"G2: Invalid primary_issue {ca.get('primary_issue')}")
            if any(si not in SECONDARY_ISSUES for si in ca.get("secondary_issues", [])):
                errors.append(f"G2: Invalid secondary_issues")
            if ca.get("case_status") not in CASE_STATUSES:
                errors.append(f"G2: Invalid case_status")
            
            rca = data.get("root_cause_analysis", {})
            for rc in rca.get("ranked_causes", []):
                if rc.get("cause_code") not in CAUSE_CODES:
                    errors.append(f"G2: Invalid cause_code {rc.get('cause_code')}")
            for rp in rca.get("responsible_parties", []):
                if rp.get("party_type") not in PARTY_TYPES:
                    errors.append(f"G2: Invalid party_type {rp.get('party_type')}")
            
            for action in data.get("resolution_actions", []):
                if action not in ACTIONS:
                    errors.append(f"G2: Invalid action {action}")

            # G3: Array limits
            ae = data.get("affected_entities", {})
            if len(ae.get("order_ids", [])) > 5: errors.append("G3: order_ids > 5")
            if len(ae.get("item_ids", [])) > 5: errors.append("G3: item_ids > 5")
            if len(ae.get("seller_ids", [])) > 3: errors.append("G3: seller_ids > 3")
            if len(ae.get("payment_ids", [])) > 5: errors.append("G3: payment_ids > 5")
            
            cc = data.get("customer_context", {})
            if len(cc.get("related_order_ids", [])) > 5: errors.append("G3: related_order_ids > 5")
            
            pc = data.get("product_context", {})
            if len(pc.get("product_ids", [])) > 5: errors.append("G3: product_ids > 5")
            if len(pc.get("category_names", [])) > 5: errors.append("G3: category_names > 5")
            
            if len(rca.get("ranked_causes", [])) > 3: errors.append("G3: ranked_causes > 3")
            if len(rca.get("responsible_parties", [])) > 3: errors.append("G3: responsible_parties > 3")
            
            if len(data.get("evidence_ids", [])) > 20: errors.append("G3: evidence_ids > 20")
            if len(data.get("resolution_actions", [])) > 5: errors.append("G3: resolution_actions > 5")

            # G4 & G5: Evidence format and exists
            for ev in data.get("evidence_ids", []):
                if not EVIDENCE_PATTERN.match(ev):
                    errors.append(f"G5: Invalid evidence format '{ev}'")
                else:
                    parts = ev.split(":", 1)
                    prefix = parts[0]
                    val = parts[1]
                    if prefix == "order" and val not in orders and orders:
                        errors.append(f"G4: Order evidence '{ev}' not in dataset")
                    elif prefix == "item" and val not in order_items and order_items:
                        errors.append(f"G4: Item evidence '{ev}' not in dataset")
                    elif prefix == "payment" and val not in order_payments and order_payments:
                        errors.append(f"G4: Payment evidence '{ev}' not in dataset")
                    elif prefix == "seller" and val not in sellers and sellers:
                        errors.append(f"G4: Seller evidence '{ev}' not in dataset")

            # G6: Rounding check
            def check_floats(obj, path=""):
                if isinstance(obj, float):
                    s = str(obj)
                    if "." in s and len(s.split(".")[1]) > 2 and obj != 0.0:
                        errors.append(f"G6: Unrounded float at {path} ({obj})")
                elif isinstance(obj, dict):
                    for k, v in obj.items():
                        check_floats(v, f"{path}.{k}" if path else k)
                elif isinstance(obj, list):
                    for idx, v in enumerate(obj):
                        check_floats(v, f"{path}[{idx}]")
            check_floats(data)

            # G7: Null consistency — check based on whether order has items
            pr = data.get("payment_reconciliation", {})
            # Determine if order has items by looking up the order_id in order_items
            case_order_id = None
            for ev in data.get("evidence_ids", []):
                if ev.startswith("order:"):
                    case_order_id = ev[6:]
                    break
            if case_order_id is None:
                # Try to get from affected_entities
                aff_oids = ae.get("order_ids", [])
                if aff_oids:
                    case_order_id = aff_oids[0]
            
            has_items = False
            if case_order_id and order_items:
                # order_items set contains "order_id:item_id" pairs
                has_items = any(oi.startswith(f"{case_order_id}:") for oi in order_items)
            
            null_fields_pr = [
                ("item_total_brl", pr.get("item_total_brl")),
                ("freight_total_brl", pr.get("freight_total_brl")),
                ("expected_total_brl", pr.get("expected_total_brl")),
                ("difference_brl", pr.get("difference_brl")),
                ("reconciled", pr.get("reconciled")),
            ]
            for fname, fval in null_fields_pr:
                if not has_items and fval is not None:
                    errors.append(f"G7_NULL_MISMATCH_{fname.upper()}")
                elif has_items and fval is None:
                    errors.append(f"G7_NULL_MISMATCH_{fname.upper()}")
            
            if pr.get("payment_total_brl") is None:
                errors.append("G7_NULL_MISMATCH_PAYMENT_TOTAL_BRL")
            
            # G8: Cross-field checks
            fr = data.get("financial_resolution", {})
            refund_val = fr.get("recommended_refund_brl", 0)
            if refund_val is None:
                refund_val = 0
            c_status = ca.get("case_status")
            is_action = (c_status == "action_required")
            is_refund = (float(refund_val) > 0)
            if is_action != is_refund:
                errors.append("G8_STATUS_REFUND_MISMATCH")
            
            conf = ca.get("confidence")
            if conf is not None and not (0 <= float(conf) <= 1):
                errors.append("G8_CONFIDENCE_RANGE")
            
            # History leak check
            related_ids = set(cc.get("related_order_ids", []))
            affected_ids = set(ae.get("order_ids", []))
            if related_ids & affected_ids:
                errors.append("G8_HISTORY_IN_AFFECTED")
            
            # G9: Ordering checks
            # Secondary issues must follow fixed order
            sec = ca.get("secondary_issues", [])
            expected_sec_order = ["multi_item_order", "multi_seller_order",
                                  "split_payment", "repeat_customer",
                                  "multiple_categories"]
            filtered = [s for s in expected_sec_order if s in sec]
            if sec != filtered:
                errors.append("G9_ORDER_SECONDARY")
            
            # Rank sequence
            ranks = [rc.get("rank") for rc in rca.get("ranked_causes", [])]
            if ranks != list(range(1, len(ranks) + 1)):
                errors.append("G9_RANK_SEQUENCE")
            
            # Timestamp format
            ts_re = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            da = data.get("delivery_analysis", {})
            for ts_field in ["delivered_at", "estimated_delivery_at", "carrier_handoff_at"]:
                ts_val = da.get(ts_field)
                if ts_val is not None and not ts_re.match(str(ts_val)):
                    errors.append(f"G9_TIMESTAMP_FORMAT_{ts_field.upper()}")
            for sh in da.get("seller_handoff_analysis", []):
                sl_val = sh.get("shipping_limit_at")
                if sl_val is not None and not ts_re.match(str(sl_val)):
                    errors.append("G9_TIMESTAMP_FORMAT_SHIPPING_LIMIT_AT")

        if not errors:
            results.append((filename, "PASS", ""))
            pass_count += 1
        else:
            results.append((filename, "FAIL", "; ".join(errors)))

    print("\nFile | Status | Errors")
    print("-" * 50)
    for res in results:
        err_str = f" | {res[2]}" if res[2] else ""
        print(f"{res[0]} | {res[1]}{err_str}")
    
    print(f"\n{pass_count}/{total} PASS")
    
    if pass_count < total:
        sys.exit(1)
    else:
        sys.exit(0)

if __name__ == "__main__":
    main()
