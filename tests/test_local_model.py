from __future__ import annotations

import pytest

from src.local_model import validate_local_model


class StubModel:
    def __init__(self, name: str, size: float) -> None:
        self.model_name = name
        self.parameter_count_billion = size

    def generate(self, prompt: str) -> str:
        return prompt


def test_local_model_at_ten_billion_is_allowed() -> None:
    validate_local_model(StubModel("local-model", 10.0))


def test_local_model_above_ten_billion_is_rejected() -> None:
    with pytest.raises(ValueError, match="10B"):
        validate_local_model(StubModel("too-large", 10.1))

