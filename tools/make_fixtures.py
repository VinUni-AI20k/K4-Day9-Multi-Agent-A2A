import json
from pathlib import Path
from src.config import INPUT_DIR, FIXTURES_DIR
from src.datastore import datastore

def generate_fixtures(num_cases: int = 12):
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    for case_file in sorted(INPUT_DIR.glob("EC_*.json"))[:num_cases]:
        with open(case_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        claimed_order_id = data.get("customer_request", {}).get("claimed_order_id", "")
        bundle = datastore.get_bundle(claimed_order_id)
        
        output_file = FIXTURES_DIR / f"{case_file.stem}.json"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(bundle.model_dump_json(indent=2))
        
        count += 1
        print(f"Generated fixture for {case_file.stem} (order_id: {claimed_order_id}) -> {output_file.name}")

    print(f"Total fixtures generated: {count}")

if __name__ == "__main__":
    generate_fixtures()
