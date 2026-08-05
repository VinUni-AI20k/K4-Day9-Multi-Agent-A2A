"""Independent submission validator.

Deliberately does not import src.agents: this is a second opinion, re-deriving
every figure from the CSV rows rather than trusting whatever produced the JSON.

    python tools/validate_output.py
    python tools/validate_output.py --dir output --strict
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

EVIDENCE_RE = re.compile(
    r"^(?:order:[^:\s]+|item:[^:\s]+:\d+|payment:[^:\s]+:\d+|seller:[^:\s]+|policy:[A-Z_]+)$"
)
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

PRIMARY_ISSUES = {
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
}
SECONDARY_ORDER = [
    "multi_item_order",
    "multi_seller_order",
    "split_payment",
    "repeat_customer",
    "multiple_categories",
]
ACTION_ORDER = [
    "issue_full_refund",
    "refund_freight",
    "explain_valid_split_payment",
    "reject_late_refund",
    "review_seller_handoff",
    "review_carrier_delay",
    "verify_refund_completion",
    "coordinate_multi_seller_case",
    "verify_payment_allocation",
]
MAIN_ACTION = {
    "canceled_order_paid": "issue_full_refund",
    "unavailable_order_paid": "issue_full_refund",
    "late_delivery_seller": "refund_freight",
    "late_delivery_logistics": "refund_freight",
    "valid_split_payment": "explain_valid_split_payment",
    "unsupported_late_claim": "reject_late_refund",
}
LIMITS = {
    "order_ids": 5, "item_ids": 5, "seller_ids": 3, "payment_ids": 5,
    "related_order_ids": 5, "product_ids": 5, "category_names": 5,
    "ranked_causes": 3, "responsible_parties": 3, "evidence_ids": 20,
    "resolution_actions": 5,
}
REQUIRED_BLOCKS = [
    "case_id", "case_assessment", "affected_entities", "customer_context",
    "product_context", "delivery_analysis", "payment_reconciliation",
    "root_cause_analysis", "evidence_ids", "financial_resolution", "resolution_actions",
]
EXPECTED_DISTRIBUTION = {
    "late_delivery_seller": 10,
    "late_delivery_logistics": 10,
    "unsupported_late_claim": 8,
    "canceled_order_paid": 8,
    "valid_split_payment": 8,
    "unavailable_order_paid": 6,
}


def read_csv(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_source() -> dict:
    orders, items, payments, sellers = {}, {}, {}, set()
    for row in read_csv("olist_orders_dataset.csv"):
        orders[row["order_id"]] = row
    for row in read_csv("olist_order_items_dataset.csv"):
        items.setdefault(row["order_id"], []).append(row)
        sellers.add(row["seller_id"])
    for row in read_csv("olist_order_payments_dataset.csv"):
        payments.setdefault(row["order_id"], []).append(row)
    return {"orders": orders, "items": items, "payments": payments, "sellers": sellers}


def variance(later: str | None, earlier: str | None) -> float | None:
    if not later or not earlier:
        return None
    try:
        a = datetime.strptime(later, "%Y-%m-%d %H:%M:%S")
        b = datetime.strptime(earlier, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return round((a - b).total_seconds() / 3600.0, 2)


def check(path: Path, src: dict) -> list[str]:
    errors: list[str] = []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"G1_PARSE: {exc}"]

    missing = [key for key in REQUIRED_BLOCKS if key not in doc]
    if missing:
        return [f"G1_SCHEMA: missing {missing}"]
    if doc["case_id"] != path.stem:
        errors.append(f"G1_SCHEMA: case_id {doc['case_id']} != filename {path.stem}")

    assessment = doc["case_assessment"]
    affected = doc["affected_entities"]
    recon = doc["payment_reconciliation"]
    delivery = doc["delivery_analysis"]
    primary = assessment["primary_issue"]
    refund = doc["financial_resolution"]["recommended_refund_brl"]

    # G2 enums
    if primary not in PRIMARY_ISSUES:
        errors.append(f"G2_ENUM_PRIMARY: {primary}")
    for issue in assessment["secondary_issues"]:
        if issue not in SECONDARY_ORDER:
            errors.append(f"G2_ENUM_SECONDARY: {issue}")
    for action in doc["resolution_actions"]:
        if action not in ACTION_ORDER:
            errors.append(f"G2_ENUM_ACTION: {action}")

    # G3 limits
    sized = {
        "order_ids": affected["order_ids"], "item_ids": affected["item_ids"],
        "seller_ids": affected["seller_ids"], "payment_ids": affected["payment_ids"],
        "related_order_ids": doc["customer_context"]["related_order_ids"],
        "product_ids": doc["product_context"]["product_ids"],
        "category_names": doc["product_context"]["category_names"],
        "ranked_causes": doc["root_cause_analysis"]["ranked_causes"],
        "responsible_parties": doc["root_cause_analysis"]["responsible_parties"],
        "evidence_ids": doc["evidence_ids"], "resolution_actions": doc["resolution_actions"],
    }
    for key, values in sized.items():
        if len(values) > LIMITS[key]:
            errors.append(f"G3_ARRAY_LIMIT_{key.upper()}: {len(values)}>{LIMITS[key]}")

    # G4/G5 evidence
    for evidence in doc["evidence_ids"]:
        if not EVIDENCE_RE.match(evidence):
            errors.append(f"G5_EVIDENCE_FORMAT: {evidence}")
            continue
        parts = evidence.split(":")
        if parts[0] == "order" and parts[1] not in src["orders"]:
            errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
        elif parts[0] == "item":
            rows = src["items"].get(parts[1], [])
            if not any(r["order_item_id"] == parts[2] for r in rows):
                errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
        elif parts[0] == "payment":
            rows = src["payments"].get(parts[1], [])
            if not any(r["payment_sequential"] == parts[2] for r in rows):
                errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")
        elif parts[0] == "seller" and parts[1] not in src["sellers"]:
            errors.append(f"G4_EVIDENCE_NOT_FOUND: {evidence}")

    # G6 rounding
    floats = [("refund", refund), ("confidence", assessment["confidence"]),
              ("delivery_variance_hours", delivery["delivery_variance_hours"])]
    floats += [(k, recon[k]) for k in
               ("item_total_brl", "freight_total_brl", "expected_total_brl", "payment_total_brl", "difference_brl")]
    floats += [("handoff_variance_hours", e["handoff_variance_hours"]) for e in delivery["seller_handoff_analysis"]]
    for label, value in floats:
        if isinstance(value, float) and round(value, 2) != value:
            errors.append(f"G6_ROUNDING: {label}={value}")

    # Re-derive from source
    order_id = affected["order_ids"][0] if affected["order_ids"] else None
    if order_id:
        rows_i = src["items"].get(order_id, [])
        rows_p = src["payments"].get(order_id, [])
        order = src["orders"].get(order_id)

        pay_total = round(sum(float(r["payment_value"]) for r in rows_p), 2)
        if round(recon["payment_total_brl"], 2) != pay_total:
            errors.append(f"G10_RECOMPUTE_PAYMENT: {recon['payment_total_brl']} != {pay_total}")

        # G7 null consistency. README section 4 names exactly these three;
        # item_total_brl and freight_total_brl are sums over an empty list and
        # stay 0.0 (confirmed by grader feedback).
        nullable = ["expected_total_brl", "difference_brl", "reconciled"]
        if not rows_i:
            for field in nullable:
                if recon[field] is not None:
                    errors.append(f"G7_NULL_MISMATCH_{field.upper()}: expected null")
            for field in ("item_total_brl", "freight_total_brl"):
                if recon[field] != 0.0:
                    errors.append(f"G7_ZERO_MISMATCH_{field.upper()}: expected 0.0, got {recon[field]}")
            for label, values in (("item_ids", affected["item_ids"]), ("seller_ids", affected["seller_ids"]),
                                  ("product_ids", doc["product_context"]["product_ids"]),
                                  ("category_names", doc["product_context"]["category_names"]),
                                  ("seller_handoff_analysis", delivery["seller_handoff_analysis"]),
                                  ("late_handoff_seller_ids", delivery["late_handoff_seller_ids"])):
                if values:
                    errors.append(f"G7_NULL_MISMATCH_EMPTY: {label} must be []")
        else:
            for field in nullable:
                if recon[field] is None:
                    errors.append(f"G7_NULL_MISMATCH_{field.upper()}: expected a value")
            freight = round(sum(float(r["freight_value"]) for r in rows_i), 2)
            price = round(sum(float(r["price"]) for r in rows_i), 2)
            if round(recon["freight_total_brl"], 2) != freight:
                errors.append(f"G10_RECOMPUTE_FREIGHT: {recon['freight_total_brl']} != {freight}")
            if round(recon["item_total_brl"], 2) != price:
                errors.append(f"G10_RECOMPUTE_ITEM: {recon['item_total_brl']} != {price}")

        if order:
            expected_variance = variance(
                order["order_delivered_customer_date"] or None, order["order_estimated_delivery_date"] or None
            )
            if delivery["delivery_variance_hours"] != expected_variance:
                errors.append(
                    f"G10_RECOMPUTE_VARIANCE: {delivery['delivery_variance_hours']} != {expected_variance}"
                )

        # G8 refund matches the policy table
        if primary in {"canceled_order_paid", "unavailable_order_paid"}:
            expected_refund = pay_total
        elif primary in {"late_delivery_seller", "late_delivery_logistics"}:
            expected_refund = round(sum(float(r["freight_value"]) for r in rows_i), 2) if rows_i else 0.0
        else:
            expected_refund = 0.0
        if round(refund, 2) != round(expected_refund, 2):
            errors.append(f"G8_REFUND_VALUE: {refund} != {expected_refund}")

    # G8 status / history leak / confidence
    expected_status = "action_required" if refund > 0 else "no_action"
    if assessment["case_status"] != expected_status:
        errors.append(f"G8_STATUS_REFUND_MISMATCH: {assessment['case_status']} with refund {refund}")
    siblings = set(doc["customer_context"]["related_order_ids"])
    if siblings & set(affected["order_ids"]):
        errors.append("G8_HISTORY_IN_AFFECTED: related order inside affected_entities")
    for evidence in doc["evidence_ids"]:
        if evidence.startswith("order:") and evidence.split(":", 1)[1] in siblings:
            errors.append(f"G8_HISTORY_IN_AFFECTED: {evidence}")
    if not 0.0 <= assessment["confidence"] <= 1.0:
        errors.append(f"G8_CONFIDENCE_RANGE: {assessment['confidence']}")

    # G9 ordering
    expected_secondary = [i for i in SECONDARY_ORDER if i in assessment["secondary_issues"]]
    if assessment["secondary_issues"] != expected_secondary:
        errors.append(f"G9_ORDER_SECONDARY: {assessment['secondary_issues']}")
    actions = doc["resolution_actions"]
    if actions and primary in MAIN_ACTION and actions[0] != MAIN_ACTION[primary]:
        errors.append(f"G9_ORDER_ACTION: first={actions[0]}")
    tail = [ACTION_ORDER.index(a) for a in actions[1:] if a in ACTION_ORDER]
    if tail != sorted(tail):
        errors.append(f"G9_ORDER_ACTION: tail unordered {actions}")
    for index, cause in enumerate(doc["root_cause_analysis"]["ranked_causes"]):
        if cause["rank"] != index + 1:
            errors.append(f"G9_RANK_SEQUENCE: {cause}")
    for key in ("delivered_at", "estimated_delivery_at", "carrier_handoff_at"):
        value = delivery[key]
        if value is not None and not TIMESTAMP_RE.match(value):
            errors.append(f"G9_TIMESTAMP_FORMAT: {key}={value}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate output/ against the CSV source")
    parser.add_argument("--dir", default=str(ROOT / "output"))
    parser.add_argument("--strict", action="store_true", help="also require the expected issue distribution")
    args = parser.parse_args(argv)

    out_dir = Path(args.dir)
    files = sorted(p for p in out_dir.glob("EC_*.json"))
    print(f"validating {len(files)} file(s) in {out_dir}\n")

    src = load_source()
    failures = 0
    distribution: Counter[str] = Counter()

    for path in files:
        errors = check(path, src)
        doc = json.loads(path.read_text(encoding="utf-8"))
        primary = doc.get("case_assessment", {}).get("primary_issue", "?")
        distribution[primary] += 1
        if errors:
            failures += 1
            print(f"{path.stem}  FAIL  {primary}")
            for error in errors[:6]:
                print(f"        - {error}")
        else:
            refund = doc["financial_resolution"]["recommended_refund_brl"]
            print(f"{path.stem}  PASS  {primary:<24} refund={refund:>8.2f}")

    print("\n--- primary issue distribution ---")
    mismatch = False
    for issue, expected in EXPECTED_DISTRIBUTION.items():
        actual = distribution.get(issue, 0)
        flag = "OK" if actual == expected else "MISMATCH"
        if actual != expected:
            mismatch = True
        print(f"  {issue:<26} {actual:>3}  (expected {expected})  {flag}")

    print(f"\ncount: {len(files)} files (need 50)")
    print(f"result: {len(files) - failures}/{len(files)} passed")
    if args.strict and mismatch:
        print("strict mode: distribution mismatch")
        return 1
    return 1 if failures or len(files) != 50 else 0


if __name__ == "__main__":
    sys.exit(main())
