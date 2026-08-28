"""Citation validator, section 9. The core guarantee: nothing reaches the UI
without a citation that resolves to a real rule or a real line in the repo.

Deterministic Python, no model involved. Runs on every generated issue before
it is shown. `ast.parse` only compiles to an AST; it never executes anything
analysed code contains (NFR5).
"""
from __future__ import annotations

import ast
import re

from detective.models import (
    FileDiff,
    Finding,
    LLMIssue,
    Precedent,
    RejectedIssue,
    RuleMatch,
    RulebookEntry,
    ValidatedIssue,
)
from detective.precedent import IndexedFunction, build_function_index_at, resolve_repo_root

_WHITESPACE_RE = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.strip())


def _quote_matches(quote: str, source: str) -> bool:
    """V4. Verbatim-substring check, tolerant of a model-added trailing period
    where it truncated mid-sentence (e.g. quoting up through "...input." when
    the rule text actually continues "...input, and must not..."). Found via
    an eval false negative: a correct R7 finding was rejected only because the
    model's quote ended in "." instead of ",". Still requires the rest of the
    quote to be an exact verbatim substring -- this does not weaken the
    anti-hallucination guarantee, it only forgives one trailing character."""
    normalized_quote = _normalize(quote)
    normalized_source = _normalize(source)
    if normalized_quote in normalized_source:
        return True
    if normalized_quote.endswith(".") and normalized_quote[:-1] in normalized_source:
        return True
    return False


def _v1_line_in_range(issue: LLMIssue, file_diff: FileDiff) -> tuple[bool, bool]:
    """Returns (passed, is_context_only)."""
    if issue.line in file_diff.added_lines:
        return True, False
    if issue.line in file_diff.context_lines:
        return True, True
    return False, False


def _v2_rule_retrieved(reference: str, retrieved_rules: list[RuleMatch]) -> bool:
    return reference in {r.rule_id for r in retrieved_rules}


def _v2b_rule_corroborated_by_finding(rule: RulebookEntry, findings_in_diff: list[Finding]) -> bool:
    """A rule tied to specific linter codes (e.g. R1 -> E501/F841) must be backed
    by a real static-analysis finding on this diff, not just cited from memory.
    Without this, an always-consider rule like R1 is trivially retrieved for
    every run, and the model can attach a fabricated claim ("X is unused") to a
    verbatim-but-irrelevant quote of the rule text and pass V2/V4 unchallenged
    (see DECISIONS.md: found via eval false positives on clean cases where the
    cited variable was, in fact, used). Rules with no linter_codes rely on
    reasoning alone and are exempt from this check."""
    if not rule.linter_codes:
        return True
    return any(f.code in rule.linter_codes for f in findings_in_diff)


def _resolve_code_reference(
    reference: str, precedents: list[Precedent], repo_slug: str | None
) -> str | None:
    """symbol:line or path:line. Returns the resolved snippet text, or None."""
    if ":" not in reference:
        return None
    left, _, right = reference.rpartition(":")
    try:
        line = int(right)
    except ValueError:
        return None

    for p in precedents:
        if (p.path == left or p.symbol == left) and p.line_start <= line <= p.line_end:
            return p.snippet

    repo_root = resolve_repo_root(repo_slug)
    if repo_root:
        index: list[IndexedFunction] = build_function_index_at(repo_root)
        for f in index:
            if (f.name == left or f.path == left) and f.line_start <= line <= f.line_end:
                return f.source
    return None


def _v5_patch_parseable(patch: str) -> bool:
    if not patch.strip():
        return False
    try:
        ast.parse(patch)
        return True
    except SyntaxError:
        pass
    # Accept a single-line replacement (not standalone-parseable, e.g. a bare
    # expression fragment) as a lighter-weight valid shape.
    return len(patch.strip().splitlines()) == 1


def _v6_test_parseable(test_code: str) -> bool:
    if not test_code.strip():
        return False
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return False
    return any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
        for node in ast.walk(tree)
    )


def validate_issue(
    issue: LLMIssue,
    file_diff: FileDiff,
    retrieved_rules: list[RuleMatch],
    rulebook: list[RulebookEntry],
    precedents: list[Precedent],
    repo_slug: str | None,
    findings_in_diff: list[Finding] | None = None,
) -> ValidatedIssue | RejectedIssue:
    findings_in_diff = findings_in_diff or []
    line_ok, is_context_only = _v1_line_in_range(issue, file_diff)
    if not line_ok:
        return RejectedIssue(issue=issue, reason="line_out_of_range")

    quote_source: str | None = None

    if issue.citation.type == "rule":
        if not _v2_rule_retrieved(issue.citation.reference, retrieved_rules):
            return RejectedIssue(issue=issue, reason="rule_not_retrieved")
        rule = next((r for r in rulebook if r.rule_id == issue.citation.reference), None)
        if rule is None:
            return RejectedIssue(issue=issue, reason="rule_not_retrieved")
        if not _v2b_rule_corroborated_by_finding(rule, findings_in_diff):
            return RejectedIssue(issue=issue, reason="rule_not_corroborated")
        quote_source = "\n".join([rule.text, rule.rationale, rule.example_bad, rule.example_good])
    else:  # citation.type == "code"
        quote_source = _resolve_code_reference(issue.citation.reference, precedents, repo_slug)
        if quote_source is None:
            return RejectedIssue(issue=issue, reason="citation_unresolvable")

    if not _quote_matches(issue.citation.quote, quote_source):
        return RejectedIssue(issue=issue, reason="quote_not_found")

    flags: list[str] = []
    if is_context_only:
        flags.append("context_line")
    if not _v5_patch_parseable(issue.suggested_patch):
        flags.append("patch_unverified")
    if not _v6_test_parseable(issue.suggested_test):
        flags.append("test_unverified")

    return ValidatedIssue(issue=issue, flags=flags)


def validate_all(
    issues: list[LLMIssue],
    file_diff: FileDiff,
    retrieved_rules: list[RuleMatch],
    rulebook: list[RulebookEntry],
    precedents: list[Precedent],
    repo_slug: str | None,
    findings_in_diff: list[Finding] | None = None,
) -> tuple[list[ValidatedIssue], list[RejectedIssue]]:
    validated: list[ValidatedIssue] = []
    rejected: list[RejectedIssue] = []
    for issue in issues:
        result = validate_issue(
            issue, file_diff, retrieved_rules, rulebook, precedents, repo_slug, findings_in_diff
        )
        if isinstance(result, ValidatedIssue):
            validated.append(result)
        else:
            rejected.append(result)
    return validated, rejected
