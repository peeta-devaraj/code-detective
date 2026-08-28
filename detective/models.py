"""Pydantic v2 contracts for every stage boundary. See CLAUDE_CODE_CONTEXT.md section 6.

Anything crossing a pipeline stage boundary is one of these models. Import from
here everywhere; do not redefine shapes locally in a stage module.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------
# 6.1 StructuredDiff
# --------------------------------------------------------------------------

ChangeType = Literal["added", "modified", "deleted", "pasted_snippet", "skipped_non_python"]


class FileDiff(BaseModel):
    path: str
    change_type: ChangeType
    added_lines: list[int] = Field(default_factory=list)
    removed_lines: list[int] = Field(default_factory=list)
    context_lines: list[int] = Field(default_factory=list)
    before_code: Optional[str] = None
    after_code: Optional[str] = None
    hunk_header: Optional[str] = None
    enclosing_symbol: Optional[str] = None


class StructuredDiff(BaseModel):
    source: Literal["seeded", "pasted", "custom"]
    case_id: Optional[str] = None
    files: list[FileDiff] = Field(default_factory=list)
    raw_diff: str = ""


# --------------------------------------------------------------------------
# 6.2 AnalysisFindings
# --------------------------------------------------------------------------

Severity = Literal["style", "low", "medium", "high"]


class Finding(BaseModel):
    line: int
    col: int
    tool: Literal["flake8", "bandit", "syntax"]
    code: str
    message: str
    severity: Severity
    in_diff: bool


class AnalysisFindings(BaseModel):
    path: str
    findings: list[Finding] = Field(default_factory=list)
    parse_error: Optional[str] = None


# --------------------------------------------------------------------------
# 6.3 RulebookEntry
# --------------------------------------------------------------------------


class RulebookEntry(BaseModel):
    rule_id: str
    title: str
    tags: list[str] = Field(default_factory=list)
    linter_codes: list[str] = Field(default_factory=list)
    text: str
    rationale: str
    example_bad: str
    example_good: str


# --------------------------------------------------------------------------
# 6.4 RetrievalResult
# --------------------------------------------------------------------------


class RuleMatch(BaseModel):
    rule_id: str
    match_reason: str
    score: int


class Precedent(BaseModel):
    symbol: str
    path: str
    line_start: int
    line_end: int
    snippet: str
    match_reason: str


class RetrievalResult(BaseModel):
    rules: list[RuleMatch] = Field(default_factory=list)
    precedents: list[Precedent] = Field(default_factory=list)


# --------------------------------------------------------------------------
# 6.5 LLM output schema (strict)
# --------------------------------------------------------------------------

IssueType = Literal["rule_violation", "defect_risk", "security_risk", "style"]
IssueSeverity = Literal["low", "medium", "high"]
CitationType = Literal["rule", "code"]


class Citation(BaseModel):
    type: CitationType
    reference: str
    quote: str


class LLMIssue(BaseModel):
    line: int
    type: IssueType
    severity: IssueSeverity
    description: str = Field(max_length=400)
    citation: Citation
    suggested_patch: str = ""
    suggested_test: str = ""


class LLMOutput(BaseModel):
    issues: list[LLMIssue] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Validated / rejected issues (section 9), attached to a ReviewRun
# --------------------------------------------------------------------------

RejectReason = Literal[
    "line_out_of_range",
    "rule_not_retrieved",
    "citation_unresolvable",
    "quote_not_found",
    "rule_not_corroborated",
]


class ValidatedIssue(BaseModel):
    issue: LLMIssue
    flags: list[Literal["context_line", "patch_unverified", "test_unverified"]] = Field(
        default_factory=list
    )


class RejectedIssue(BaseModel):
    issue: LLMIssue
    reason: RejectReason


# --------------------------------------------------------------------------
# 6.6 ReviewRun
# --------------------------------------------------------------------------

RunMode = Literal["seeded", "pasted", "custom", "replay"]
RunStatus = Literal["ok", "no_issues", "error"]
Backend = Literal["local", "hosted_fallback"]


class RunError(BaseModel):
    code: str
    message: str
    detail: Optional[str] = None


class LatencyMs(BaseModel):
    analysis: int = 0
    retrieval: int = 0
    llm: int = 0
    total: int = 0


class RunMeta(BaseModel):
    model: str = "code-detective"
    backend: Backend = "local"
    prompt_tokens_est: int = 0
    latency_ms: LatencyMs = Field(default_factory=LatencyMs)
    attempts: int = 1
    reductions_applied: list[str] = Field(default_factory=list)


class ReviewRun(BaseModel):
    run_id: str
    created_at: str
    mode: RunMode
    case_id: Optional[str] = None
    diff: StructuredDiff
    findings: list[AnalysisFindings] = Field(default_factory=list)
    retrieval: RetrievalResult = Field(default_factory=RetrievalResult)
    issues: list[ValidatedIssue] = Field(default_factory=list)
    rejected_issues: list[RejectedIssue] = Field(default_factory=list)
    status: RunStatus
    error: Optional[RunError] = None
    meta: RunMeta = Field(default_factory=RunMeta)
