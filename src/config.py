"""Runtime configuration. Model metadata remains in source for auditability."""
from __future__ import annotations
import os
from pathlib import Path

HF_MODEL = "Qwen/Qwen2.5-7B-Instruct"
HF_MODEL_PARAMETER_SIZE_B = 7.6
HF_PROVIDER = "auto"
LLM_TEMPERATURE = 0.0
LLM_MAX_TOKENS = 256
LLM_SEED = 42

def load_dotenv(path: str = ".env") -> None:
    """Small dependency-free .env reader; environment variables take priority."""
    env_file = Path(path)
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
