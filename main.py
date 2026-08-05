"""
main.py  (revised — genuine multi-agent trace logging)
"""
from __future__ import annotations
import json, os, sys, time, traceback
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from core.data_fetcher  import DataFetcher
from agents.coordinator import CoordinatorAgent
from core.llm_client    import LLM_MODEL, LLM_PROVIDER

INPUT_DIR  = Path("input")
OUTPUT_DIR = Path("output")
LOG_DIR    = Path("logging")
TRACE_FILE = Path("trace.jsonl")
META_FILE  = Path("metadata.json")


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)
    LOG_DIR.mkdir(exist_ok=True)

    print("=" * 65)
    print("  Olist Multi-Agent Dispute Resolution System")
    print(f"  Model : {LLM_MODEL}  |  Provider: {LLM_PROVIDER}")
    print("=" * 65)

    print("\n[1/3] Loading Olist CSV dataset …")
    fetcher = DataFetcher(data_dir="data")
    print("      ✓ Done.\n")

    input_files = sorted(INPUT_DIR.glob("EC_*.json"))
    if not input_files:
        print(f"ERROR: No EC_*.json files in {INPUT_DIR}/"); sys.exit(1)
    print(f"[2/3] Found {len(input_files)} cases.\n")

    coordinator = CoordinatorAgent(data_fetcher=fetcher)
    _write_metadata()

    print("[3/3] Processing cases …\n")
    all_trace: list[str] = []
    ok = err = 0

    for inp in input_files:
        t0         = time.time()
        case_input = json.loads(inp.read_text(encoding="utf-8"))
        case_id    = case_input.get("case_id", inp.stem)
        order_id   = case_input["customer_request"]["claimed_order_id"]

        try:
            result, agent_traces = coordinator.process_case(case_input)
            elapsed = round(time.time() - t0, 3)

            # Write output JSON
            (OUTPUT_DIR / f"{case_id}.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            primary    = result["case_assessment"]["primary_issue"]
            confidence = result["case_assessment"]["confidence"]

            # Build trace entry for this case (includes all agent sub-traces)
            case_trace = {
                "ts":         datetime.now(timezone.utc).isoformat(),
                "case_id":    case_id,
                "order_id":   order_id,
                "status":     "success",
                "primary_issue":  primary,
                "case_status":    result["case_assessment"]["case_status"],
                "confidence":     confidence,
                "elapsed_s":      elapsed,
                "agent_calls":    agent_traces,   # ← real LLM call traces
            }
            all_trace.append(json.dumps(case_trace, ensure_ascii=False))
            ok += 1
            print(f"  ✓ {case_id}  │ {primary:<30} │ conf={confidence:.2f} │ {elapsed:.2f}s │ {len(agent_traces)} LLM calls")

        except Exception as exc:
            elapsed = round(time.time() - t0, 3)
            case_trace = {
                "ts":       datetime.now(timezone.utc).isoformat(),
                "case_id":  case_id,
                "order_id": order_id,
                "status":   "error",
                "error":    str(exc),
                "traceback": traceback.format_exc(),
                "elapsed_s": elapsed,
            }
            all_trace.append(json.dumps(case_trace, ensure_ascii=False))
            err += 1
            print(f"  ✗ {case_id}  │ ERROR: {exc}")

    # Write trace (overwrite — only latest run)
    TRACE_FILE.write_text("\n".join(all_trace) + "\n", encoding="utf-8")

    print("\n" + "=" * 65)
    print(f"  Done: {ok} success | {err} error")
    print(f"  Output  → {OUTPUT_DIR}/")
    print(f"  Trace   → {TRACE_FILE}")
    print(f"  Metadata→ {META_FILE}")
    print("=" * 65)


def _write_metadata():
    meta = {
        "model":          LLM_MODEL,
        "provider":       LLM_PROVIDER,
        "parameter_size": "8B",
        "framework":      "Custom multi-agent Python system (no LangChain orchestration)",
        "runtime":        "Python 3.12",
        "policy_version": "EC_POLICY_V2",
        "agent_roles": {
            "coordinator":         "Case Manager — orchestrates all agents, assembles output",
            "customer_agent":      "Customer Relations Officer — LLM: customer identity & risk",
            "order_audit_agent":   "Order Audit Specialist — LLM: order/product/seller analysis",
            "billing_agent":       "Billing Auditor — LLM: payment reconciliation assessment",
            "logistics_agent":     "Logistics Investigator — LLM: delivery timeline & culprit",
            "policy_adjudicator":  "Chief Claims Adjudicator — LLM: applies EC_POLICY_V2",
            "verifier":            "QA Controller — Python: schema validation & array caps",
        },
        "llm_agents":   ["customer_agent", "order_audit_agent",
                          "billing_agent", "logistics_agent", "policy_adjudicator"],
        "python_only":  ["coordinator (data fetch)", "verifier", "all arithmetic calculations"],
        "handoff_pattern": (
            "Each LLM agent produces a structured report → "
            "coordinator passes reports to next agent → "
            "policy_adjudicator synthesizes all 4 reports → "
            "verifier validates final JSON"
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    META_FILE.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG_DIR.mkdir(exist_ok=True)
    (LOG_DIR / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
