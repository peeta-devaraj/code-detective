"""Static analysis, FR3. Section 7.2.

No stage may execute analyzed code (section 0 rule 5). flake8 and bandit are run
as subprocesses against a temp file; ast.parse (compile-only, never exec) is used
to detect a syntax error before bothering with either tool.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from detective.config import REPO_ROOT, STATIC_ANALYSIS_TIMEOUT_S
from detective.models import AnalysisFindings, Finding

_SAFE_BASENAME_RE = re.compile(r"[^A-Za-z0-9_.-]")

# Findings on these codes can move blame onto a nearby context line even when
# the offending token itself sits outside added_lines (section 7.2 filter rule).
_CONTEXT_BLAME_CODES = {"F821", "F841", "E999"}

_LOW_LOW_BANDIT = {"issue_severity": "LOW", "issue_confidence": "LOW"}


def _sanitised_basename(path: str) -> str:
    base = Path(path).name or "snippet"
    base = _SAFE_BASENAME_RE.sub("_", base)
    if not base.endswith(".py"):
        base = f"{base}.py"
    return base


def _run_flake8(tmpfile: Path) -> tuple[list[Finding], bool]:
    fmt = "%(path)s|||%(row)d|||%(col)d|||%(code)s|||%(text)s"
    setup_cfg = REPO_ROOT / "setup.cfg"
    cmd = [
        sys.executable,
        "-m",
        "flake8",
        "--exit-zero",
        f"--format={fmt}",
        f"--config={setup_cfg}",
        str(tmpfile),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=STATIC_ANALYSIS_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        return [], True

    findings: list[Finding] = []
    for line in proc.stdout.splitlines():
        parts = line.split("|||")
        if len(parts) != 5:
            continue
        _, row, col, code, text = parts
        severity = "style"
        findings.append(
            Finding(
                line=int(row),
                col=int(col),
                tool="flake8",
                code=code,
                message=text.strip(),
                severity=severity,
                in_diff=False,  # filled in by filter_findings
            )
        )
    return findings, False


def _run_bandit(tmpfile: Path) -> tuple[list[Finding], bool]:
    cmd = [sys.executable, "-m", "bandit", "-q", "-f", "json", str(tmpfile)]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=STATIC_ANALYSIS_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        return [], True

    if not proc.stdout.strip():
        return [], False
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return [], False

    findings: list[Finding] = []
    severity_map = {"LOW": "low", "MEDIUM": "medium", "HIGH": "high"}
    for result in payload.get("results", []):
        severity = result.get("issue_severity", "LOW")
        confidence = result.get("issue_confidence", "LOW")
        if severity == "LOW" and confidence == "LOW":
            continue  # noise, per section 7.2
        findings.append(
            Finding(
                line=result["line_number"],
                col=1,
                tool="bandit",
                code=result["test_id"],
                message=result["issue_text"].strip(),
                severity=severity_map.get(severity, "medium"),
                in_diff=False,
            )
        )
    return findings, False


def filter_findings(
    findings: list[Finding], added_lines: list[int], context_lines: list[int]
) -> list[Finding]:
    added = set(added_lines)
    context = set(context_lines)
    kept: list[Finding] = []
    for f in findings:
        if f.line in added:
            kept.append(f.model_copy(update={"in_diff": True}))
        elif f.line in context and f.code in _CONTEXT_BLAME_CODES:
            kept.append(f.model_copy(update={"in_diff": True}))
        else:
            kept.append(f.model_copy(update={"in_diff": False}))
    return kept


def analyze_file(path: str, after_code: str, added_lines: list[int], context_lines: list[int]) -> AnalysisFindings:
    """Run flake8 + bandit on after_code, filter to the diff, per FR3 / section 7.2."""
    try:
        ast.parse(after_code)
    except SyntaxError as exc:
        syntax_finding = Finding(
            line=exc.lineno or 1,
            col=exc.offset or 1,
            tool="syntax",
            code="E999",
            message=str(exc.msg),
            severity="high",
            in_diff=(exc.lineno or 1) in set(added_lines) | set(context_lines),
        )
        return AnalysisFindings(path=path, findings=[syntax_finding], parse_error="syntax_error")

    basename = _sanitised_basename(path)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpfile = Path(tmpdir) / basename
        tmpfile.write_text(after_code, encoding="utf-8")

        flake8_findings, flake8_timed_out = _run_flake8(tmpfile)
        bandit_findings, bandit_timed_out = _run_bandit(tmpfile)

    if flake8_timed_out and bandit_timed_out:
        return AnalysisFindings(path=path, findings=[], parse_error="analysis_timeout")

    all_findings = flake8_findings + bandit_findings
    filtered = filter_findings(all_findings, added_lines, context_lines)
    return AnalysisFindings(path=path, findings=filtered, parse_error=None)
