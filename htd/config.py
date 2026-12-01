"""Project paths and shared constants. All paths are anchored to the project root."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data" / "raw"
LLM_CACHE_DIR = ROOT / "data" / "llm_cache"
RESULTS_DIR = ROOT / "results"
FIGURES_DIR = RESULTS_DIR / "figures"
MODELS_DIR = ROOT / "models"

# Real Groq responses recorded for this project (see README, "LLM results").
DEFAULT_LLM_CACHE = LLM_CACHE_DIR / "gpt-oss-120b__security_analyst_v1.jsonl"
CLEAN_FP_CACHE = LLM_CACHE_DIR / "gpt-oss-120b__fp_check_25_clean.jsonl"

SEED = 42
MAX_FEATURES = 1000
# Identifiers/keywords as whole tokens, plus each operator/punctuation character.
TOKEN_PATTERN = r"[A-Za-z_]\w*|\S"


def load_dotenv() -> None:
    """Reads KEY=VALUE lines from <root>/.env without overriding existing variables."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
