"""Ingestion, FR1/FR2. Two paths (seeded, pasted), one output type: StructuredDiff.

Section 7.1. Diffs are always parsed and, where a pasted diff needs to be applied
against a known repo file, applied in memory. Never shells out to `patch` and
never writes into a demo repo's working tree.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Optional

import git
import unidiff

from detective.config import (
    CUSTOM_REPO_MAX_FILES,
    DIFF_UNIFIED_CONTEXT_LINES,
    REPOS_DIR,
)
from detective.models import FileDiff, StructuredDiff

_NULL_BYTE_RE = re.compile("\x00")


def validate_custom_repo_path(repo_path: str) -> Path:
    """Section 15-style input hardening, extended to a user-supplied local path
    instead of pasted text. Never clones from a URL and never extracts an
    upload -- only ever reads a directory the user already has on disk, so
    the remote-fetch / archive-extraction attack surfaces never exist here.
    Raises ValueError with a message safe to show the user on any failure."""
    if not repo_path or not repo_path.strip():
        raise ValueError("repo_path is required")
    resolved = Path(repo_path).expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"'{repo_path}' is not a directory that exists on this machine")
    if not (resolved / ".git").is_dir():
        raise ValueError(f"'{repo_path}' is not a git repository (no .git directory)")
    try:
        resolved.relative_to(REPOS_DIR.resolve())
        raise ValueError("this path is one of the locked demo repos -- use mode: 'seeded' instead")
    except ValueError as exc:
        if "locked demo repos" in str(exc):
            raise
        # relative_to raised because it's genuinely outside REPOS_DIR -- fine.
    file_count = 0
    for _ in resolved.rglob("*.py"):
        file_count += 1
        if file_count > CUSTOM_REPO_MAX_FILES:
            raise ValueError(
                f"repo has more than {CUSTOM_REPO_MAX_FILES} Python files; "
                "point this at a smaller subdirectory, or raise CUSTOM_REPO_MAX_FILES"
            )
    return resolved


def find_enclosing_symbol(source: str, target_line: int) -> Optional[str]:
    """Innermost FunctionDef/ClassDef containing target_line, walking the post-change AST."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    best: Optional[ast.AST] = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", None) or start
            if start <= target_line <= end:
                if best is None or start > best.lineno:  # innermost = latest start
                    best = node
    return best.name if best is not None else None


def _apply_hunks(before_lines: list[str], patched_file: unidiff.PatchedFile) -> list[str]:
    """Apply a PatchedFile's hunks to before_lines (no trailing newlines) in memory."""
    result: list[str] = []
    cursor = 0
    for hunk in patched_file:
        hunk_start = hunk.source_start - 1
        result.extend(before_lines[cursor:hunk_start])
        cursor = hunk_start
        for line in hunk:
            text = line.value.rstrip("\n")
            if line.is_context:
                result.append(text)
                cursor += 1
            elif line.is_removed:
                cursor += 1
            elif line.is_added:
                result.append(text)
    result.extend(before_lines[cursor:])
    return result


def _collect_line_numbers(patched_file: unidiff.PatchedFile) -> tuple[list[int], list[int], list[int]]:
    added, removed, context = [], [], []
    for hunk in patched_file:
        for line in hunk:
            if line.is_added and line.target_line_no is not None:
                added.append(line.target_line_no)
            elif line.is_removed and line.source_line_no is not None:
                removed.append(line.source_line_no)
            elif line.is_context and line.target_line_no is not None:
                context.append(line.target_line_no)
    return added, removed, context


def _file_diff_from_patched_file(
    patched_file: unidiff.PatchedFile,
    before_code: Optional[str],
    after_code: Optional[str],
) -> FileDiff:
    path = patched_file.path
    if not path.endswith(".py"):
        return FileDiff(
            path=path,
            change_type="skipped_non_python",
            hunk_header=str(patched_file[0]) if len(patched_file) else None,
        )

    added, removed, context = _collect_line_numbers(patched_file)

    if after_code is None and before_code is not None:
        after_lines = _apply_hunks(before_code.splitlines(), patched_file)
        after_code = "\n".join(after_lines) + ("\n" if after_lines else "")
    elif after_code is None:
        # No known repo file to apply against: approximate after_code from the
        # diff's own added/context lines. May not be a syntactically complete
        # file; that is a known limitation of an unanchored pasted diff.
        approx_lines: list[str] = []
        for hunk in patched_file:
            for line in hunk:
                if line.is_added or line.is_context:
                    approx_lines.append(line.value.rstrip("\n"))
        after_code = "\n".join(approx_lines) + ("\n" if approx_lines else "")

    if patched_file.is_added_file:
        change_type = "added"
    elif patched_file.is_removed_file:
        change_type = "deleted"
    else:
        change_type = "modified"

    enclosing = None
    anchor_candidates = sorted(added) if added else sorted(context)
    for anchor_line in anchor_candidates:
        enclosing = find_enclosing_symbol(after_code, anchor_line)
        if enclosing is not None:
            break

    hunk_header = None
    if len(patched_file):
        hunk_header = str(patched_file[0]).splitlines()[0]

    return FileDiff(
        path=path,
        change_type=change_type,
        added_lines=sorted(set(added)),
        removed_lines=sorted(set(removed)),
        context_lines=sorted(set(context)),
        before_code=before_code,
        after_code=after_code,
        hunk_header=hunk_header,
        enclosing_symbol=enclosing,
    )


_WORKING_TREE = "WORKING_TREE"  # sentinel head_ref: uncommitted changes vs base_ref


def _structured_diff_from_git_refs(
    repo_path: Path, source: str, case_id: Optional[str], base_ref: str, head_ref: str
) -> StructuredDiff:
    """Shared low-level diff generation: works identically for a locked demo
    repo or an arbitrary local repo the caller has already validated."""
    repo = git.Repo(repo_path)
    if head_ref == _WORKING_TREE:
        raw_diff = repo.git.diff(base_ref, unified=DIFF_UNIFIED_CONTEXT_LINES)
    else:
        raw_diff = repo.git.diff(base_ref, head_ref, unified=DIFF_UNIFIED_CONTEXT_LINES)
    patch_set = unidiff.PatchSet(raw_diff)

    def _show(ref: str, path: str) -> Optional[str]:
        try:
            return repo.git.show(f"{ref}:{path}")
        except git.GitCommandError:
            return None

    files: list[FileDiff] = []
    for patched_file in patch_set:
        path = patched_file.path
        before_code = None if patched_file.is_added_file else _show(base_ref, path)
        if patched_file.is_removed_file:
            after_code = None
        elif head_ref == _WORKING_TREE:
            working_file = repo_path / path
            after_code = working_file.read_text(encoding="utf-8", errors="ignore") if working_file.is_file() else None
        else:
            after_code = _show(head_ref, path)
        files.append(_file_diff_from_patched_file(patched_file, before_code, after_code))

    return StructuredDiff(source=source, case_id=case_id, files=files, raw_diff=raw_diff)


def structured_diff_from_seeded(repo_slug: str, case_id: str, base_sha: str, head_sha: str) -> StructuredDiff:
    """FR1: generate a diff between two commits in a locked demo repo."""
    repo_path = REPOS_DIR / repo_slug / "repo"
    return _structured_diff_from_git_refs(repo_path, "seeded", case_id, base_sha, head_sha)


def structured_diff_from_custom_repo(
    repo_path: str, base_ref: str, head_ref: str = _WORKING_TREE
) -> StructuredDiff:
    """Diff a repo the user already has cloned locally -- not the 3 locked demo
    repos. `head_ref` defaults to the working tree (uncommitted changes vs
    base_ref); pass an explicit ref/sha to diff two committed states instead.
    Caller (detective.api / detective.pipeline) is responsible for path
    validation via `validate_custom_repo_path` before calling this."""
    resolved = validate_custom_repo_path(repo_path)
    return _structured_diff_from_git_refs(resolved, "custom", None, base_ref, head_ref)


def _looks_like_unified_diff(text: str) -> bool:
    return "@@" in text and ("---" in text or "+++" in text)


def _find_repo_file_text(target_path: str) -> Optional[str]:
    """Best-effort lookup of target_path's current content across locked demo repos."""
    if not target_path or ".." in Path(target_path).parts:
        return None
    basename = Path(target_path).name
    for repo_dir in REPOS_DIR.iterdir():
        source = repo_dir / "repo"
        if not source.is_dir():
            continue
        candidate = source / target_path
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8", errors="ignore")
        for match in source.rglob(basename):
            if match.is_file():
                return match.read_text(encoding="utf-8", errors="ignore")
    return None


def structured_diff_from_pasted(diff_text: str) -> StructuredDiff:
    """FR2: accept a unified diff or a bare snippet typed/pasted by a judge."""
    if "\x00" in diff_text:
        raise ValueError("diff text contains null bytes")

    if not _looks_like_unified_diff(diff_text):
        return StructuredDiff(
            source="pasted",
            case_id=None,
            files=[
                FileDiff(
                    path="pasted_snippet.py",
                    change_type="pasted_snippet",
                    added_lines=list(range(1, len(diff_text.splitlines()) + 1)),
                    removed_lines=[],
                    context_lines=[],
                    before_code=None,
                    after_code=diff_text,
                    hunk_header=None,
                    enclosing_symbol=find_enclosing_symbol(diff_text, 1),
                )
            ],
            raw_diff=diff_text,
        )

    try:
        patch_set = unidiff.PatchSet(diff_text)
    except Exception as exc:
        raise ValueError(f"could not parse pasted diff: {exc}") from exc

    files: list[FileDiff] = []
    for patched_file in patch_set:
        before_code = _find_repo_file_text(patched_file.path) if not patched_file.is_added_file else None
        files.append(_file_diff_from_patched_file(patched_file, before_code, None))

    return StructuredDiff(source="pasted", case_id=None, files=files, raw_diff=diff_text)
