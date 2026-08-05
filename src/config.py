import os
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
INPUT_DIR = DATA_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
LOG_DIR = BASE_DIR / "logging"
PROMPTS_DIR = BASE_DIR / "prompts"
TESTS_DIR = BASE_DIR / "tests"
FIXTURES_DIR = TESTS_DIR / "fixtures" / "bundles"

# Ensure essential output/log directories exist
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

# LLM configuration. The model identity and published parameter count stay in
# source so the README's <=10B hard gate is independently auditable.
LLM_MODEL = "Qwen/Qwen2.5-7B-Instruct"
LLM_PARAM_SIZE_B = 7.6
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai-compatible")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0"))
LLM_SEED = int(os.getenv("LLM_SEED", "42"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "1024"))
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
AGENT_TIMEOUT_SECONDS = float(os.getenv("AGENT_TIMEOUT_SECONDS", "60"))
LLM_API_KEY = os.getenv("OPENAI_API_KEY", "")
LLM_BASE_URL = os.getenv("OPENAI_BASE_URL", None)

# Category Name Translation Toggle (Q1: True = English, False = Portuguese original)
CATEGORY_TRANSLATE_TO_ENGLISH = False

# Workflow Constraints
MAX_REPAIR_ROUNDS = 2
