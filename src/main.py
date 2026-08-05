"""CLI entry point.

    python -m src.main --all
    python -m src.main --case EC_007
    python -m src.main --all --resume --workers 4
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from src.agentic import AgenticCoordinator
from src.config import INPUT_DIR, METADATA_PATH, OUTPUT_DIR, TRACE_PATH, metadata_block
from src.datastore import get_store, summary
from src.graph import Coordinator
from src.llm import LLMClient
from src.trace import TraceWriter, new_run_id, utc_now


def load_cases(case_ids: list[str] | None) -> list[dict]:
    cases = []
    for path in sorted(Path(INPUT_DIR).glob("EC_*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        if case_ids and case["case_id"] not in case_ids:
            continue
        cases.append(case)
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="K4 Day 09 multi-agent dispute resolution")
    parser.add_argument("--case", action="append", help="run one case id, repeatable")
    parser.add_argument("--all", action="store_true", help="run every case in input/")
    parser.add_argument("--resume", action="store_true", help="skip cases that already have output")
    parser.add_argument("--workers", type=int, default=1, help="parallel cases (1 keeps the trace ordered)")
    parser.add_argument("--no-llm", action="store_true", help="disable the reviewer channel")
    parser.add_argument(
        "--agentic",
        action="store_true",
        help="LLM planner controls every step and may retry/replan dynamically",
    )
    parser.add_argument(
        "--require-remote",
        action="store_true",
        help="fail instead of using any offline/canned agent fallback",
    )
    args = parser.parse_args(argv)

    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.agentic and args.no_llm:
        parser.error("--agentic cannot be combined with --no-llm")

    if not args.all and not args.case:
        parser.error("choose --all or --case EC_001")

    cases = load_cases(args.case)
    if not cases:
        print("no matching case found in input/", file=sys.stderr)
        return 2

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.resume:
        cases = [c for c in cases if not (OUTPUT_DIR / f"{c['case_id']}.json").exists()]
        if not cases:
            print("every case already has an output file; nothing to do")
            return 0

    run_id = new_run_id()
    started = utc_now()
    wall_start = datetime.now()

    store = get_store()
    print(f"datastore: {summary(store)}")

    llm = LLMClient(
        enabled=not args.no_llm,
        require_remote=True if args.agentic else (args.require_remote or None),
    )
    print(f"reviewer backend: {llm.backend} · model: {llm.model} · api key: {'set' if llm.api_key else 'missing'}")

    failed: list[str] = []
    with TraceWriter(run_id, TRACE_PATH) as trace:
        coordinator = (
            AgenticCoordinator(store=store, llm=llm, trace=trace)
            if args.agentic
            else Coordinator(store=store, llm=llm, trace=trace)
        )
        for index, (case, payload, errors, exc) in enumerate(
            _run_cases(coordinator, cases, args.workers), start=1
        ):
            case_id = case["case_id"]
            if exc is not None:
                trace.emit("error", case_id=case_id, error=str(exc)[:500])
                print(f"[{index:>2}/{len(cases)}] {case_id}  ERROR  {exc}")
                failed.append(case_id)
                continue

            (OUTPUT_DIR / f"{case_id}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            status = "OK  " if not errors else "FAIL"
            if errors:
                failed.append(case_id)
            print(
                f"[{index:>2}/{len(cases)}] {case_id}  {status}  "
                f"{payload['case_assessment']['primary_issue']:<24} "
                f"refund={payload['financial_resolution']['recommended_refund_brl']:>8.2f}"
                + (f"  {errors[:2]}" if errors else "")
            )

        trace_lines = trace.lines
        trace_counts = trace.counts

    finished = utc_now()
    METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    METADATA_PATH.write_text(
        json.dumps(
            metadata_block(
                run_id,
                started,
                finished,
                {
                    "cases_total": len(cases),
                    "cases_passed": len(cases) - len(failed),
                    "cases_failed": len(failed),
                    "failed_case_ids": failed,
                    "trace_lines": trace_lines,
                    "trace_events": trace_counts,
                    "duration_seconds": round((datetime.now() - wall_start).total_seconds(), 2),
                    "llm_backend_selected": llm.backend,
                    "llm_remote_calls": llm.remote_calls,
                    "llm_fallback_calls": llm.fallback_calls,
                    "llm_breaker_open": llm.breaker_open,
                    "llm_require_remote": llm.require_remote,
                    "execution_mode": "llm_planner" if args.agentic else "fixed_graph",
                },
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print(f"\n{len(cases) - len(failed)}/{len(cases)} passed · trace {trace_lines} lines · run {run_id}")
    print(f"reviewer: {llm.remote_calls} remote call(s), {llm.fallback_calls} offline fallback(s)")
    if llm.fallback_calls and llm.last_error:
        print(f"  last reviewer error: {llm.last_error}")
    if getattr(llm, "breaker_open", False):
        print("  circuit breaker tripped: remote reviewer disabled for this run")
    if failed:
        print(f"failed: {failed}")
    return 1 if failed else 0


def _run_cases(coordinator: Coordinator, cases: list[dict], workers: int):
    """Run cases concurrently while yielding results in stable input order."""
    if workers == 1:
        for case in cases:
            try:
                payload, errors = coordinator.run_case(case)
                yield case, payload, errors, None
            except Exception as exc:
                yield case, None, None, exc
        return

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(coordinator.run_case, case) for case in cases]
        for case, future in zip(cases, futures):
            try:
                payload, errors = future.result()
                yield case, payload, errors, None
            except Exception as exc:
                yield case, None, None, exc


if __name__ == "__main__":
    raise SystemExit(main())
