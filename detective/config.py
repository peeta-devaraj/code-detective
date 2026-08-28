"""Single source for environment configuration. Section 8.2."""
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DETECTIVE_BACKEND = os.environ.get("DETECTIVE_BACKEND", "local")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DETECTIVE_MODEL = os.environ.get("DETECTIVE_MODEL", "code-detective")
DETECTIVE_NUM_CTX = int(os.environ.get("DETECTIVE_NUM_CTX", "32768"))
DETECTIVE_TIMEOUT_S = int(os.environ.get("DETECTIVE_TIMEOUT_S", "120"))
# Model's native context ceiling is 32768 (see PREFLIGHT.md); reserve ~4000
# tokens for the system prompt + model output, budget the rest for the user
# prompt (rulebook + findings + precedent + code window).
DETECTIVE_MAX_PROMPT_TOKENS = int(os.environ.get("DETECTIVE_MAX_PROMPT_TOKENS", "28000"))
DETECTIVE_HOSTED_API_KEY = os.environ.get("DETECTIVE_HOSTED_API_KEY")
DETECTIVE_EXTENDED_MODE = os.environ.get("DETECTIVE_EXTENDED_MODE", "0") == "1"
DETECTIVE_DB = os.environ.get("DETECTIVE_DB", str(REPO_ROOT / "detective.db"))

RULEBOOK_PATH = REPO_ROOT / "rules" / "rulebook.json"
REPOS_DIR = REPO_ROOT / "repos"

# Input caps, section 10.
MAX_DIFF_TEXT_BYTES = 100_000
MAX_DIFF_FILES = 20
MAX_DIFF_LINES = 5000

# Custom (user-supplied local path) repo caps. Same spirit as the diff caps
# above: bound the blast radius of an arbitrary repo on a laptop, not just an
# arbitrary diff. A file count cap on the AST-walk during precedent indexing;
# an individual-file size cap so one huge generated file can't blow up a
# single ast.parse call.
CUSTOM_REPO_MAX_FILES = int(os.environ.get("DETECTIVE_CUSTOM_REPO_MAX_FILES", "3000"))
CUSTOM_REPO_MAX_FILE_BYTES = int(os.environ.get("DETECTIVE_CUSTOM_REPO_MAX_FILE_BYTES", "500000"))

# Static analysis, section 7.2.
STATIC_ANALYSIS_TIMEOUT_S = 20

# Prompt assembly, section 8.3 / section 19 default. Widened once the model
# alias moved to its native 32768-token ceiling (see PREFLIGHT.md) -- real
# repos have bigger files than the 3 locked demo repos, and the token budget
# above now has plenty of room for a bigger window before the reduction
# ladder in prompt.py needs to trim anything.
DIFF_UNIFIED_CONTEXT_LINES = 3
PROMPT_CONTEXT_WINDOW_LINES = 60
PROMPT_CONTEXT_WINDOW_LINES_MIN = 20
SMALL_FILE_LINE_THRESHOLD = 300
