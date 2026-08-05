from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from src.data_repository import OlistRepository

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def get_repo() -> OlistRepository:
    return OlistRepository(ROOT / "data")


def load_case(case_id: str) -> dict:
    return json.loads((ROOT / "input" / f"{case_id}.json").read_text(encoding="utf-8-sig"))


def load_output(case_id: str) -> dict:
    return json.loads((ROOT / "output" / f"{case_id}.json").read_text(encoding="utf-8"))

