import json
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from src.config import INPUT_DIR, OUTPUT_DIR
from src.graph import app_graph
from src.trace import tracer

def process_case(case_file: Path) -> bool:
    case_id = case_file.stem
    output_file = OUTPUT_DIR / f"{case_id}.json"
    tracer.emit("case_start", case_id=case_id)

    try:
        with open(case_file, "r", encoding="utf-8") as f:
            input_payload = json.load(f)

        initial_state = {
            "case_id": case_id,
            "input_payload": input_payload,
            "handoffs": [],
            "repair_round": 0
        }

        final_state = app_graph.invoke(initial_state)
        verifier_errors = final_state.get("verifier_errors", [])
        if verifier_errors:
            error_message = f"Verification failed: {verifier_errors}"
            tracer.emit(
                "case_end",
                case_id=case_id,
                status="failed",
                error=error_message,
            )
            print(f"❌ Failed {case_id}: {error_message}")
            return False

        tracer.emit("case_end", case_id=case_id, status="success")
        print(f"✅ Processed {case_id} -> {output_file.name}")
        return True
    except Exception as e:
        tracer.emit("case_end", case_id=case_id, status="failed", error=str(e))
        print(f"❌ Failed {case_id}: {e}")
        return False


def positive_worker_count(value: str) -> int:
    workers = int(value)
    if workers < 1:
        raise argparse.ArgumentTypeError("workers must be at least 1")
    return workers


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-Agent E-commerce Dispute Resolution Runner")
    parser.add_argument("--case", type=str, help="Process a single case (e.g. EC_001)")
    parser.add_argument("--all", action="store_true", help="Process all cases in input directory")
    parser.add_argument("--resume", action="store_true", help="Skip cases that already have output JSON")
    parser.add_argument("--workers", type=positive_worker_count, default=4, help="Number of parallel worker threads for batch processing")
    args = parser.parse_args()

    if args.case:
        case_name = args.case if args.case.endswith(".json") else f"{args.case}.json"
        case_path = INPUT_DIR / case_name
        if not case_path.exists():
            print(f"Error: Case file {case_path} does not exist.")
            return 1
        if tracer.run_id is None:
            tracer.start_run()
        return 0 if process_case(case_path) else 1
    elif args.all:
        if tracer.run_id is None:
            tracer.start_run()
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
        return 0 if success_count == len(cases) else 1
    else:
        parser.print_help()
        return 0

if __name__ == "__main__":
    raise SystemExit(main())
