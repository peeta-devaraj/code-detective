"""Code precedent retrieval, FR4. Section 7.4.

Bounded, AST-based sibling lookup. No embeddings, no vector store: the repo is
small and this is exact and explainable. Parsing only (ast.parse), never
imports or executes anything from the analysed repo (NFR5).
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

from detective.config import CUSTOM_REPO_MAX_FILE_BYTES, CUSTOM_REPO_MAX_FILES, REPOS_DIR
from detective.models import Precedent

_MIN_FUNCTIONS_FOR_PRECEDENT = 3
_MIN_SCORE = 2
_SNIPPET_MAX_LINES = 40


@dataclass
class IndexedFunction:
    name: str
    path: str  # relative to repo root, posix-style
    class_name: str | None
    line_start: int
    line_end: int
    args: list[str]
    calls: set[str]
    source: str


def _extract_calls(node: ast.AST) -> set[str]:
    calls: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                calls.add(func.id)
            elif isinstance(func, ast.Attribute):
                calls.add(func.attr)
    return calls


def _index_function(node, path: str, class_name: str | None, source_lines: list[str]) -> IndexedFunction:
    start = node.lineno
    end = getattr(node, "end_lineno", start)
    args = [a.arg for a in node.args.args]
    snippet = "\n".join(source_lines[start - 1 : end])
    return IndexedFunction(
        name=node.name,
        path=path,
        class_name=class_name,
        line_start=start,
        line_end=end,
        args=args,
        calls=_extract_calls(node),
        source=snippet,
    )


def build_function_index_at(repo_root: Path) -> list[IndexedFunction]:
    """Index every top-level and class-level function under repo_root. Bounded
    by CUSTOM_REPO_MAX_FILES (stop indexing beyond that many .py files) and
    CUSTOM_REPO_MAX_FILE_BYTES (skip individual files bigger than that) so an
    arbitrary local repo (not just the small locked demo repos) can't turn
    this into an unbounded walk. Read + ast.parse only, never imports or
    executes anything (NFR5)."""
    index: list[IndexedFunction] = []
    if not repo_root.is_dir():
        return index
    files_seen = 0
    for py_file in sorted(repo_root.rglob("*.py")):
        if ".git" in py_file.parts:
            continue
        files_seen += 1
        if files_seen > CUSTOM_REPO_MAX_FILES:
            break
        try:
            if py_file.stat().st_size > CUSTOM_REPO_MAX_FILE_BYTES:
                continue
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(text)
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        rel_path = py_file.relative_to(repo_root).as_posix()
        source_lines = text.splitlines()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                index.append(_index_function(node, rel_path, None, source_lines))
            elif isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        index.append(_index_function(child, rel_path, node.name, source_lines))
    return index


def build_function_index(repo_slug: str) -> list[IndexedFunction]:
    """Back-compat wrapper for the locked demo repos, keyed by slug."""
    return build_function_index_at(REPOS_DIR / repo_slug / "repo")


def resolve_repo_root(repo_slug_or_path: str | Path | None) -> Path | None:
    """Accepts either a locked demo repo's slug ("flaskcart") or an absolute
    path to an arbitrary local repo (custom mode) and returns the directory to
    index/precedent-match against. Used everywhere a caller previously only
    ever had a slug, so both modes share one code path."""
    if repo_slug_or_path is None:
        return None
    p = Path(repo_slug_or_path)
    if p.is_absolute() or p.exists():
        return p
    return REPOS_DIR / repo_slug_or_path / "repo"


def _index_target_from_after_code(after_code: str, path: str, symbol: str) -> IndexedFunction | None:
    try:
        tree = ast.parse(after_code)
    except SyntaxError:
        return None
    source_lines = after_code.splitlines()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol:
            return _index_function(node, path, None, source_lines)
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == symbol:
                    return _index_function(child, path, node.name, source_lines)
    return None


def _shared_name_tokens(a: str, b: str) -> set[str]:
    return set(a.split("_")) & set(b.split("_"))


def _score(target: IndexedFunction, candidate: IndexedFunction) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []

    if candidate.path == target.path:
        score += 2
        reasons.append("same module")
    elif candidate.class_name is not None and candidate.class_name == target.class_name:
        score += 2
        reasons.append(f"same class ({candidate.class_name})")

    shared_tokens = _shared_name_tokens(target.name, candidate.name)
    if shared_tokens:
        score += len(shared_tokens)
        reasons.append("name tokens: " + ",".join(sorted(shared_tokens)))

    if abs(len(target.args) - len(candidate.args)) <= 1:
        score += 1
        reasons.append("similar arity")

    shared_calls = target.calls & candidate.calls
    if shared_calls:
        contribution = min(len(shared_calls), 2)
        score += contribution
        reasons.append("shared calls: " + ",".join(sorted(shared_calls)[:2]))

    return score, reasons


def retrieve_precedents_at(
    repo_root: Path | None, changed_path: str, changed_symbol: str | None, after_code: str
) -> list[Precedent]:
    """Repo-root-based precedent lookup -- works identically for a locked demo
    repo or an arbitrary local repo the caller has already validated."""
    if not repo_root or not changed_symbol:
        return []

    index = build_function_index_at(repo_root)
    if len(index) < _MIN_FUNCTIONS_FOR_PRECEDENT:
        return []

    target = _index_target_from_after_code(after_code, changed_path, changed_symbol)
    if target is None:
        return []

    candidates = [
        f for f in index if not (f.path == target.path and f.name == target.name and f.line_start == target.line_start)
    ]

    scored = []
    for candidate in candidates:
        score, reasons = _score(target, candidate)
        if score >= _MIN_SCORE:
            scored.append((score, candidate, reasons))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:2]

    precedents = []
    for score, candidate, reasons in top:
        lines = candidate.source.splitlines()[:_SNIPPET_MAX_LINES]
        precedents.append(
            Precedent(
                symbol=candidate.name,
                path=candidate.path,
                line_start=candidate.line_start,
                line_end=candidate.line_end,
                snippet="\n".join(lines),
                match_reason="; ".join(reasons),
            )
        )
    return precedents


def retrieve_precedents(
    repo_slug: str | None, changed_path: str, changed_symbol: str | None, after_code: str
) -> list[Precedent]:
    """Back-compat wrapper accepting either a locked demo repo's slug or an
    absolute path to an arbitrary local repo (custom mode)."""
    return retrieve_precedents_at(resolve_repo_root(repo_slug), changed_path, changed_symbol, after_code)
