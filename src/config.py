import os
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
INPUT_DIR = DATA_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
LOG_DIR = BASE_DIR / "logging"
TESTS_DIR = BASE_DIR / "tests"
FIXTURES_DIR = TESTS_DIR / "fixtures" / "bundles"

# Ensure essential output/log directories exist
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

# LLM Configuration (Hardcoded in source code per README Rule 4)
LLM_MODEL = "gpt-4o-mini"
LLM_PARAM_SIZE = "<=10B"
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0"))
LLM_SEED = int(os.getenv("LLM_SEED", "42"))
LLM_API_KEY = os.getenv("OPENAI_API_KEY", "")
LLM_BASE_URL = os.getenv("OPENAI_BASE_URL", None)

# Category Name Translation Toggle (Q1: True = English, False = Portuguese original)
CATEGORY_TRANSLATE_TO_ENGLISH = False

# Workflow Constraints
MAX_REPAIR_ROUNDS = 2
