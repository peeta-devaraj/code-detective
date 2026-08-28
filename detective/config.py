"""Single source for environment configuration. Section 8.2."""
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DETECTIVE_BACKEND = os.environ.get("DETECTIVE_BACKEND", "local")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DETECTIVE_MODEL = os.environ.get("DETECTIVE_MODEL", "code-detective")
DETECTIVE_NUM_CTX = int(os.environ.get("DETECTIVE_NUM_CTX", "8192"))
DETECTIVE_TIMEOUT_S = int(os.environ.get("DETECTIVE_TIMEOUT_S", "120"))
DETECTIVE_MAX_PROMPT_TOKENS = int(os.environ.get("DETECTIVE_MAX_PROMPT_TOKENS", "6400"))
DETECTIVE_HOSTED_API_KEY = os.environ.get("DETECTIVE_HOSTED_API_KEY")
DETECTIVE_EXTENDED_MODE = os.environ.get("DETECTIVE_EXTENDED_MODE", "0") == "1"
DETECTIVE_DB = os.environ.get("DETECTIVE_DB", str(REPO_ROOT / "detective.db"))

RULEBOOK_PATH = REPO_ROOT / "rules" / "rulebook.json"
REPOS_DIR = REPO_ROOT / "repos"

# Input caps, section 10.
MAX_DIFF_TEXT_BYTES = 100_000
MAX_DIFF_FILES = 20
MAX_DIFF_LINES = 5000

# Static analysis, section 7.2.
STATIC_ANALYSIS_TIMEOUT_S = 20

# Prompt assembly, section 8.3 / section 19 default.
DIFF_UNIFIED_CONTEXT_LINES = 3
PROMPT_CONTEXT_WINDOW_LINES = 20
PROMPT_CONTEXT_WINDOW_LINES_MIN = 8
SMALL_FILE_LINE_THRESHOLD = 120
