"""Accurate runtime metadata without guessing proprietary parameter counts."""

from __future__ import annotations

import json
import platform
from importlib.metadata import version
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dispute_resolution.config import (
    FRAMEWORK_NAME,
    FRAMEWORK_VERSION,
    MODEL_APPROVAL,
    MODEL_NAME,
    MODEL_PARAMETER_SIZE,
)
from dispute_resolution.observability.trace import utc_now


class MetadataModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelMetadata(MetadataModel):
    name: str
    parameter_size: str
    approval: str


class FrameworkMetadata(MetadataModel):
    name: str
    version: str


class RuntimeDetails(MetadataModel):
    python: str
    os: str
    started_at: str
    duration_seconds: float = Field(ge=0)
    case_count: int = Field(ge=0, le=50)


class RuntimeMetadata(MetadataModel):
    run_id: str
    model: ModelMetadata
    framework: FrameworkMetadata
    runtime: RuntimeDetails

    @model_validator(mode="after")
    def ensure_submission_constants(self) -> "RuntimeMetadata":
        if self.model.name != MODEL_NAME:
            raise ValueError("metadata model must match the hardcoded source model")
        if self.model.parameter_size != MODEL_PARAMETER_SIZE:
            raise ValueError("metadata must not invent a proprietary parameter count")
        return self


def build_metadata(
    *,
    run_id: str,
    case_count: int,
    duration_seconds: float,
    started_at: str | None = None,
) -> RuntimeMetadata:
    installed_framework_version = version("langgraph")
    if installed_framework_version != FRAMEWORK_VERSION:
        raise RuntimeError(
            "Installed LangGraph version does not match the submission constant: "
            f"{installed_framework_version} != {FRAMEWORK_VERSION}"
        )
    return RuntimeMetadata(
        run_id=run_id,
        model=ModelMetadata(
            name=MODEL_NAME,
            parameter_size=MODEL_PARAMETER_SIZE,
            approval=MODEL_APPROVAL,
        ),
        framework=FrameworkMetadata(
            name=FRAMEWORK_NAME,
            version=installed_framework_version,
        ),
        runtime=RuntimeDetails(
            python=platform.python_version(),
            os=platform.platform(),
            started_at=started_at or utc_now(),
            duration_seconds=round(duration_seconds, 2),
            case_count=case_count,
        ),
    )


def write_metadata(metadata: RuntimeMetadata, path: str | Path) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(metadata.model_dump(mode="json"), ensure_ascii=False, indent=2)
    destination.write_text(text + "\n", encoding="utf-8")
