import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import FIXTURES_DIR
from src.datastore import datastore


# Stable fixture selection covering the 12 scenarios in SYSTEM_DESIGN §9.0.
# Filenames are fixture slots, not coupled to data/input/EC_XXX.json.
SCENARIO_FIXTURES = (
    ("EC_001", "9b75cdaf2d85857ef023980e15d01546", "delivered_on_time"),
    ("EC_002", "eb09635680fadffb33358e40b05c9029", "late_due_to_seller"),
    ("EC_003", "6c1798a95735e69db81fe92f8c40bdb4", "late_due_to_carrier"),
    ("EC_004", "5d9c5817e278892b7498d90bfa28ade8", "canceled_with_payment"),
    ("EC_005", "3a20bcc250e5404ca717dfa90e8a9c05", "multi_seller"),
    ("EC_006", "21ca56b276a6b8d082a1261f33786085", "split_payment_mismatch"),
    ("EC_007", "cf788ee4258fde5130bb5651bda63918", "late_carrier_variant"),
    ("EC_008", "23c312ca9f0242a48a95e5643bee2645", "split_payment_reconciled"),
    ("EC_009", "03caa2c082116e1d31e67e9ae3700499", "more_than_five_items"),
    ("EC_010", "919baca007d9525b6668c18f79a33197", "multi_seller_variant"),
    ("EC_011", "00000000000000000000000000000000", "order_not_found"),
    ("EC_012", "73628c6d02ed8f6134d9752cd7b83c2a", "unavailable_no_items"),
)


def generate_fixtures() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

    for case_id, order_id, scenario in SCENARIO_FIXTURES:
        bundle = datastore.get_bundle(order_id)
        output_file = FIXTURES_DIR / f"{case_id}.json"
        output_file.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
        print(f"{case_id}: {scenario} ({order_id}) -> {output_file.name}")

    print(f"Generated {len(SCENARIO_FIXTURES)} scenario fixtures")


if __name__ == "__main__":
    generate_fixtures()
