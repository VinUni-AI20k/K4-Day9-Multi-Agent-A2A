"""
CLI entrypoint — OWNED BY PERSON D.

Usage:
  python -m src.main --case EC_004
  python -m src.main --all
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="E-commerce dispute resolution pipeline")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--case", help="Process single case e.g. EC_004")
    group.add_argument("--all", action="store_true", help="Process all input/EC_*.json")
    parser.add_argument("--input-dir", type=Path, default=ROOT / "input")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--trace", type=Path, default=ROOT / "trace.jsonl")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    # Lazy import — fails clearly until Person A implements repository
    from src.agents.base import TraceLogger
    from src.agents.coordinator import load_case_input, process_case, write_case_output
    from src.data.repository import OlistRepository

    repo = OlistRepository(args.data_dir)
    trace = TraceLogger(args.trace)
    trace.reset()

    if args.case:
        case_files = [args.input_dir / f"{args.case}.json"]
    else:
        case_files = sorted(args.input_dir.glob("EC_*.json"))

    for case_path in case_files:
        case_input = load_case_input(case_path)
        output = process_case(repo, case_input, trace)
        out_path = args.output_dir / case_path.name
        write_case_output(out_path, output)
        print(f"OK {case_input['case_id']} -> {out_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
