"""Stage and zip the submission.

Default layout -- README section 8, and what the grader actually accepts:

    submission.zip
    +- output/
       |- EC_001.json
       |  ...
       +- EC_050.json

Exactly 50 entries, nothing else. The grader rejects any extra member, so
trace.jsonl, metadata.json and architecture.md stay in the repo and are graded
from there, not from this archive.

  --mode full           also include trace.jsonl + metadata.json (Codelab section 6)
  --with-architecture   with --mode full, also include architecture.md

Everything is staged into submission/ first so the contents can be inspected
before the archive is created. Files are picked by whitelist, never by
blacklist, so no .env, cache or OS metadata can slip in.

    python tools/package.py
    python tools/package.py --mode full --with-architecture
"""

from __future__ import annotations

import argparse
import json
import re
import shutil  # noqa: F401  (kept for copy2)
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r"^EC_\d{3}\.json$")
EXPECTED_CASES = 50

CORE_EXTRAS = {
    "trace.jsonl": ROOT / "logging" / "trace.jsonl",
    "metadata.json": ROOT / "logging" / "metadata.json",
}
ARCHITECTURE = {"architecture.md": ROOT / "architecture.md"}


def extras_for(mode: str, with_architecture: bool) -> dict[str, Path]:
    if mode != "full":
        return {}
    return {**CORE_EXTRAS, **(ARCHITECTURE if with_architecture else {})}


def collect_cases(out_dir: Path) -> tuple[list[Path], list[str]]:
    files, skipped = [], []
    for path in sorted(out_dir.iterdir()):
        if path.is_file() and NAME_RE.match(path.name):
            files.append(path)
        elif path.is_file():
            skipped.append(path.name)
    return files, skipped


def validate_cases(files: list[Path]) -> list[str]:
    problems = []
    seen = set()
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append(f"{path.name}: invalid JSON ({exc})")
            continue
        if doc.get("case_id") != path.stem:
            problems.append(f"{path.name}: case_id is {doc.get('case_id')}")
        seen.add(path.stem)
    missing = [f"EC_{i:03d}" for i in range(1, EXPECTED_CASES + 1) if f"EC_{i:03d}" not in seen]
    if missing:
        problems.append(f"missing case files: {missing}")
    return problems


def validate_extras(extras: dict[str, Path]) -> list[str]:
    if not extras:
        return []
    problems = []
    for name, path in extras.items():
        if not path.exists():
            problems.append(f"{name}: not found at {path}")
        elif path.stat().st_size == 0:
            problems.append(f"{name}: file is empty")
    trace = extras["trace.jsonl"]
    if trace.exists() and trace.stat().st_size:
        lines = trace.read_text(encoding="utf-8").strip().splitlines()
        cases = set()
        for line in lines:
            try:
                cases.add(json.loads(line)["case_id"])
            except Exception:
                problems.append("trace.jsonl: contains a line that is not valid JSON")
                break
        if len(cases) < EXPECTED_CASES:
            problems.append(f"trace.jsonl: only covers {len(cases)} cases, expected {EXPECTED_CASES}")
    meta = extras["metadata.json"]
    if meta.exists() and meta.stat().st_size:
        try:
            doc = json.loads(meta.read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append(f"metadata.json: invalid JSON ({exc})")
        else:
            for key in ("cohort", "policy_version", "framework", "models", "runtime"):
                if key not in doc:
                    problems.append(f"metadata.json: missing '{key}'")
            models = doc.get("models") or []
            if not models:
                problems.append("metadata.json: no model declared")
            for model in models:
                size = model.get("parameter_size_b")
                if size is None:
                    problems.append("metadata.json: model has no parameter_size_b")
                elif size > 10:
                    problems.append(f"metadata.json: {model.get('model_name')} is {size}B, over the 10B limit")
    return problems


def clear(stage_dir: Path, keep: set[str]) -> None:
    """Empty the staging tree, tolerating mounts that refuse deletes.

    Whatever cannot be removed is overwritten by the copy step; only stale
    entries that are no longer part of the submission would linger, and those
    are reported rather than silently shipped.
    """
    if not stage_dir.exists():
        return
    stale = []
    for path in sorted(stage_dir.rglob("*"), reverse=True):
        rel = path.relative_to(stage_dir).as_posix()
        if rel in keep:
            continue
        try:
            path.rmdir() if path.is_dir() else path.unlink()
        except OSError:
            if path.is_file():
                stale.append(rel)
    if stale:
        print(f"WARNING: could not remove {len(stale)} stale staged file(s): {stale[:5]}")


def stage(stage_dir: Path, files: list[Path], extras: dict[str, Path]) -> list[tuple[Path, str]]:
    """Materialise the exact tree that goes into the zip."""
    keep = {"output"} | {f"output/{p.name}" for p in files} | set(extras)
    clear(stage_dir, keep)
    (stage_dir / "output").mkdir(parents=True, exist_ok=True)

    entries: list[tuple[Path, str]] = []
    for path in files:
        target = stage_dir / "output" / path.name
        shutil.copy2(path, target)
        entries.append((target, f"output/{path.name}"))

    for name, source in extras.items():
        target = stage_dir / name
        shutil.copy2(source, target)
        entries.append((target, name))
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage and zip the submission")
    parser.add_argument("--dir", default=str(ROOT / "output"), help="folder holding the 50 case files")
    parser.add_argument("--stage", default=str(ROOT / "submission"), help="staging folder")
    parser.add_argument("--out", default=str(ROOT / "submission.zip"))
    parser.add_argument(
        "--mode",
        choices=["output-only", "full"],
        default="output-only",
        help="output-only (default, what the grader accepts) or full (adds trace + metadata)",
    )
    parser.add_argument("--with-architecture", action="store_true", help="with --mode full, add architecture.md")
    parser.add_argument("--force", action="store_true", help="package despite validation problems")
    args = parser.parse_args(argv)

    out_dir = Path(args.dir)
    if not out_dir.is_dir():
        print(f"ABORT: {out_dir} does not exist", file=sys.stderr)
        return 1

    extras = extras_for(args.mode, args.with_architecture)
    files, skipped = collect_cases(out_dir)
    if skipped:
        print(f"excluded {len(skipped)} non-case file(s): {skipped}")

    problems = validate_cases(files) + validate_extras(extras)
    if len(files) != EXPECTED_CASES:
        problems.insert(0, f"found {len(files)} case files, expected {EXPECTED_CASES}")

    if problems:
        print("\nvalidation problems:")
        for problem in problems:
            print(f"  - {problem}")
        if not args.force:
            print("\nABORT: nothing was written. Re-run with --force to override.", file=sys.stderr)
            return 1
        print("\n--force given: packaging anyway\n")

    stage_dir = Path(args.stage)
    entries = stage(stage_dir, files, extras)

    target = Path(args.out)
    # "w" truncates, so a stale archive cannot leak old entries; unlinking first
    # is only a tidiness step and some mounts refuse it.
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, arcname in entries:
            archive.write(source, arcname=arcname)

    print(f"staged  {stage_dir}")
    print(f"wrote   {target}  ({target.stat().st_size / 1024:.1f} KB, mode={args.mode})")
    print("\narchive contents:")
    with zipfile.ZipFile(target) as archive:
        names = sorted(archive.namelist())
        cases = [n for n in names if n.startswith("output/")]
        others = [n for n in names if not n.startswith("output/")]
        print(f"  output/           {len(cases)} files  ({cases[0].split('/')[1]} .. {cases[-1].split('/')[1]})")
        for name in others:
            print(f"  {name:<18} {archive.getinfo(name).file_size / 1024:.1f} KB")

    # Final contract check on the archive itself, not on what we meant to write.
    expected = [f"output/EC_{i:03d}.json" for i in range(1, EXPECTED_CASES + 1)]
    if args.mode == "output-only" and names != expected:
        unexpected = sorted(set(names) - set(expected))
        absent = sorted(set(expected) - set(names))
        print("\nABORT: archive does not match output/EC_001.json .. output/EC_050.json", file=sys.stderr)
        if unexpected:
            print(f"  unexpected entries: {unexpected}", file=sys.stderr)
        if absent:
            print(f"  missing entries: {absent}", file=sys.stderr)
        return 1
    print(f"\nOK: {len(names)} entries, exactly as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
