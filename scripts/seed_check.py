"""Secret scan + license check on demo repos (section 15, NFR6).

Run once when repos are locked and once before submission:
    python scripts/seed_check.py
Exits non-zero and prints every hit if anything looks like a secret, or if a
demo repo is missing a LICENSE file.
"""
import re
import sys
from pathlib import Path

REPOS_DIR = Path(__file__).resolve().parent.parent / "repos"

SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("OpenAI-style key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("GitHub token", re.compile(r"ghp_[A-Za-z0-9]{36}")),
    ("PEM private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("generic password assignment", re.compile(r"(?i)password\s*=\s*['\"][^'\"]{4,}['\"]")),
]

SKIP_DIR_NAMES = {".git", "__pycache__"}


def iter_repo_files():
    for repo_dir in sorted(REPOS_DIR.iterdir()):
        if not repo_dir.is_dir():
            continue
        source = repo_dir / "repo"
        if not source.is_dir():
            continue
        yield repo_dir.name, source


def scan_secrets() -> list[str]:
    problems = []
    for slug, source in iter_repo_files():
        for path in source.rglob("*"):
            if not path.is_file():
                continue
            if any(part in SKIP_DIR_NAMES for part in path.parts):
                continue
            if path.name == ".env" or path.suffix == ".env":
                problems.append(f"{slug}: {path} is a .env file, must not ship in a demo repo")
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if "\x00" in text:
                continue
            for name, pattern in SECRET_PATTERNS:
                if pattern.search(text):
                    problems.append(f"{slug}: {path} matches {name}")
    return problems


def check_licenses() -> list[str]:
    problems = []
    for slug, source in iter_repo_files():
        if not (source / "LICENSE").exists():
            problems.append(f"{slug}: missing LICENSE file")
    return problems


def main() -> int:
    problems = scan_secrets() + check_licenses()
    if problems:
        print("seed_check FAILED:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("seed_check clean: no secrets found, every demo repo has a LICENSE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
