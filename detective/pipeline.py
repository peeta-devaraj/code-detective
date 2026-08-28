"""Orchestration: ties every stage together and returns a ReviewRun.

Runnable standalone: `python -m detective.pipeline --repo flaskcart --case flaskcart-001`
Section 0 rule 4: every stage is independently runnable; this is the one that
ties them together end to end.
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from datetime import datetime, timezone

from detective.analysis import analyze_file
from detective.config import DETECTIVE_MODEL
from detective.diffing import (
    structured_diff_from_custom_repo,
    structured_diff_from_pasted,
    structured_diff_from_seeded,
    validate_custom_repo_path,
)
from detective.llm import call_llm
from detective.models import (
    AnalysisFindings,
    LatencyMs,
    Precedent,
    ReviewRun,
    RuleMatch,
    RunError,
    RunMeta,
    StructuredDiff,
)
from detective.precedent import retrieve_precedents
from detective.prompt import SYSTEM_PROMPT, build_user_prompt, effective_changed_lines
from detective.rulebook import load_rulebook, retrieve_rules
from detective.validate import validate_all


def _run_single_file(
    file_diff, repo_context, rulebook, timings: dict
) -> tuple[AnalysisFindings, list[RuleMatch], list[Precedent], list, list]:
    """repo_context is either a locked demo repo's slug or an absolute path to
    an arbitrary local repo (custom mode) -- retrieve_precedents/validate_all
    both resolve either shape via detective.precedent.resolve_repo_root."""
    t0 = time.perf_counter()
    findings = analyze_file(file_diff.path, file_diff.after_code or "", file_diff.added_lines, file_diff.context_lines)
    timings["analysis"] = timings.get("analysis", 0) + int((time.perf_counter() - t0) * 1000)

    findings_in_diff = [f for f in findings.findings if f.in_diff]

    t0 = time.perf_counter()
    after_lines = (file_diff.after_code or "").splitlines()
    changed_line_text = "\n".join(
        after_lines[n - 1] for n in effective_changed_lines(file_diff) if 0 < n <= len(after_lines)
    )
    rule_matches = retrieve_rules(
        [f.code for f in findings_in_diff], changed_line_text, file_diff.enclosing_symbol, rulebook
    )
    precedents = retrieve_precedents(repo_context, file_diff.path, file_diff.enclosing_symbol, file_diff.after_code or "")
    timings["retrieval"] = timings.get("retrieval", 0) + int((time.perf_counter() - t0) * 1000)

    rules = [r for r in rulebook if r.rule_id in {m.rule_id for m in rule_matches}]

    if findings.parse_error == "syntax_error":
        # Skip the LLM entirely; the syntax error is the sole, definitive finding.
        return findings, rule_matches, precedents, [], []

    prompt = build_user_prompt(file_diff, findings_in_diff, rules, precedents)

    t0 = time.perf_counter()
    llm_result = call_llm(SYSTEM_PROMPT, prompt.text)
    timings["llm"] = timings.get("llm", 0) + llm_result.latency_ms
    timings["attempts"] = max(timings.get("attempts", 1), llm_result.attempts)
    timings.setdefault("reductions", []).extend(prompt.reductions_applied)
    timings["prompt_tokens_est"] = timings.get("prompt_tokens_est", 0) + prompt.prompt_tokens_est
    timings["backend"] = llm_result.backend

    if llm_result.error is not None:
        timings["error"] = llm_result.error
        return findings, rule_matches, precedents, [], []

    validated, rejected = validate_all(
        llm_result.output.issues,
        file_diff,
        rule_matches,
        rulebook,
        precedents,
        repo_context,
        findings_in_diff=findings_in_diff,
    )
    return findings, rule_matches, precedents, validated, rejected


def run_review(
    mode: str,
    repo_slug: str | None = None,
    case_id: str | None = None,
    base_sha: str | None = None,
    head_sha: str | None = None,
    diff_text: str | None = None,
    repo_path: str | None = None,
    base_ref: str | None = None,
    head_ref: str | None = None,
) -> ReviewRun:
    run_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    rulebook = load_rulebook()

    repo_context: str | None = repo_slug  # what precedent/validate resolve against
    if mode in ("seeded", "replay"):
        diff = structured_diff_from_seeded(repo_slug, case_id, base_sha, head_sha)
    elif mode == "custom":
        diff = structured_diff_from_custom_repo(repo_path, base_ref or "HEAD", head_ref or "WORKING_TREE")
        # Re-resolve to the same absolute path structured_diff_from_custom_repo
        # validated, so precedent/validate see the identical directory even if
        # the caller passed a relative path or "~".
        repo_context = str(validate_custom_repo_path(repo_path))
    else:
        diff = structured_diff_from_pasted(diff_text or "")

    py_files = [f for f in diff.files if f.change_type != "skipped_non_python"]

    all_findings: list[AnalysisFindings] = []
    all_rule_matches: list[RuleMatch] = []
    all_precedents: list[Precedent] = []
    all_validated = []
    all_rejected = []
    timings: dict = {}
    run_error: RunError | None = None

    if not py_files:
        all_findings = [
            AnalysisFindings(path=f.path, findings=[], parse_error=None) for f in diff.files
        ]
    else:
        for file_diff in py_files:
            findings, rule_matches, precedents, validated, rejected = _run_single_file(
                file_diff, repo_context, rulebook, timings
            )
            all_findings.append(findings)
            all_rule_matches.extend(rule_matches)
            all_precedents.extend(precedents)
            all_validated.extend(validated)
            all_rejected.extend(rejected)
            if "error" in timings and run_error is None:
                run_error = RunError(code=timings["error"]["code"], message=timings["error"]["message"])

    # Dedup rule matches by rule_id, keeping the highest score.
    dedup_rules: dict[str, RuleMatch] = {}
    for rm in all_rule_matches:
        if rm.rule_id not in dedup_rules or rm.score > dedup_rules[rm.rule_id].score:
            dedup_rules[rm.rule_id] = rm

    if run_error is not None:
        status = "error"
    elif all_validated:
        status = "ok"
    else:
        status = "no_issues"

    latency = LatencyMs(
        analysis=timings.get("analysis", 0),
        retrieval=timings.get("retrieval", 0),
        llm=timings.get("llm", 0),
        total=timings.get("analysis", 0) + timings.get("retrieval", 0) + timings.get("llm", 0),
    )
    meta = RunMeta(
        model=DETECTIVE_MODEL,
        backend=timings.get("backend", "local"),
        prompt_tokens_est=timings.get("prompt_tokens_est", 0),
        latency_ms=latency,
        attempts=timings.get("attempts", 1),
        reductions_applied=timings.get("reductions", []),
    )

    return ReviewRun(
        run_id=run_id,
        created_at=created_at,
        mode=mode,
        case_id=case_id,
        diff=diff,
        findings=all_findings,
        retrieval={"rules": list(dedup_rules.values()), "precedents": all_precedents},
        issues=all_validated,
        rejected_issues=all_rejected,
        status=status,
        error=run_error,
        meta=meta,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the code-detective pipeline end to end.")
    parser.add_argument("--repo", dest="repo_slug", help="Demo repo slug, e.g. flaskcart")
    parser.add_argument("--case", dest="case_id", help="Case id from that repo's cases.json")
    parser.add_argument("--diff-file", dest="diff_file", help="Path to a pasted diff/snippet file")
    parser.add_argument("--repo-path", dest="repo_path", help="Path to a real local git repo (custom mode)")
    parser.add_argument("--base-ref", dest="base_ref", default="HEAD", help="Custom mode: base ref/sha (default HEAD)")
    parser.add_argument(
        "--head-ref",
        dest="head_ref",
        default="WORKING_TREE",
        help="Custom mode: head ref/sha, or WORKING_TREE for uncommitted changes (default)",
    )
    parser.add_argument("--output", dest="output", help="Write the ReviewRun JSON here (default: stdout)")
    args = parser.parse_args()

    if args.repo_path:
        run = run_review("custom", repo_path=args.repo_path, base_ref=args.base_ref, head_ref=args.head_ref)
    elif args.repo_slug and args.case_id:
        import json as _json
        from pathlib import Path

        from detective.config import REPOS_DIR

        cases = _json.loads((REPOS_DIR / args.repo_slug / "cases.json").read_text())
        case = next(c for c in cases if c["case_id"] == args.case_id)
        run = run_review(
            "seeded",
            repo_slug=args.repo_slug,
            case_id=args.case_id,
            base_sha=case["base_sha"],
            head_sha=case["head_sha"],
        )
    elif args.diff_file:
        text = open(args.diff_file, encoding="utf-8").read()
        run = run_review("pasted", diff_text=text)
    else:
        parser.error("provide --repo-path, --repo/--case, or --diff-file")
        return

    output_json = run.model_dump_json(indent=2)
    if args.output:
        open(args.output, "w", encoding="utf-8").write(output_json)
    else:
        print(output_json)


if __name__ == "__main__":
    main()
