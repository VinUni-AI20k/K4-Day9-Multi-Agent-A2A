import json
import sys
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from src.config import INPUT_DIR, OUTPUT_DIR
from src.graph import app_graph
from src.trace import tracer

def process_case(case_file: Path) -> bool:
    case_id = case_file.stem
    output_file = OUTPUT_DIR / f"{case_id}.json"
    
    try:
        with open(case_file, "r", encoding="utf-8") as f:
            input_payload = json.load(f)

        initial_state = {
            "case_id": case_id,
            "input_payload": input_payload,
            "handoffs": [],
            "repair_round": 0
        }

        tracer.emit("case_start", case_id=case_id)
        
        final_state = app_graph.invoke(initial_state)
        output_data = final_state.get("final_output", {})

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        tracer.emit("case_end", case_id=case_id, status="success")
        print(f"✅ Processed {case_id} -> {output_file.name}")
        return True
    except Exception as e:
        tracer.emit("case_end", case_id=case_id, status="failed", error=str(e))
        print(f"❌ Failed {case_id}: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Multi-Agent E-commerce Dispute Resolution Runner")
    parser.add_argument("--case", type=str, help="Process a single case (e.g. EC_001)")
    parser.add_argument("--all", action="store_true", help="Process all cases in input directory")
    parser.add_argument("--resume", action="store_true", help="Skip cases that already have output JSON")
    parser.add_argument("--workers", type=int, default=4, help="Number of parallel worker threads for batch processing")
    args = parser.parse_args()

    if args.case:
        case_name = args.case if args.case.endswith(".json") else f"{args.case}.json"
        case_path = INPUT_DIR / case_name
        if not case_path.exists():
            print(f"Error: Case file {case_path} does not exist.")
            sys.exit(1)
        process_case(case_path)
    elif args.all:
        cases = sorted(list(INPUT_DIR.glob("EC_*.json")))
        if args.resume:
            cases = [c for c in cases if not (OUTPUT_DIR / f"{c.stem}.json").exists()]
        
        print(f"Starting batch processing of {len(cases)} cases with {args.workers} workers...")
        success_count = 0
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(process_case, c): c for c in cases}
            for future in as_completed(futures):
                if future.result():
                    success_count += 1

        print(f"\nBatch processing complete: {success_count}/{len(cases)} cases succeeded.")
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
