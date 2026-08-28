"""Eval harness, section 14. Runs every case in eval/cases/*.json three times,
computes precision/recall/false-positive/citation-validity/schema-success/latency,
and writes eval/RESULTS.md plus eval/raw_results.json (the underlying data, so
RESULTS.md numbers are reproducible without re-running the model).

    python -m eval.run_eval
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from detective.pipeline import run_review  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent
CASES_DIR = EVAL_DIR / "cases"
RUNS_PER_CASE = 3


def load_cases() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(CASES_DIR.glob("*.json"))]


def line_close_enough(actual: int, expected: int) -> bool:
    return abs(actual - expected) <= 1


def run_all() -> list[dict]:
    cases = load_cases()
    records = []
    total_calls = len(cases) * RUNS_PER_CASE
    call_n = 0
    for case in cases:
        for attempt in range(1, RUNS_PER_CASE + 1):
            call_n += 1
            print(f"[{call_n}/{total_calls}] {case['case_id']} run {attempt}/{RUNS_PER_CASE}", flush=True)
            t0 = time.perf_counter()
            run = run_review(
                "seeded",
                repo_slug=case["repo_slug"],
                case_id=case["case_id"],
                base_sha=case["diff_source"]["base_sha"],
                head_sha=case["diff_source"]["head_sha"],
            )
            wall_ms = int((time.perf_counter() - t0) * 1000)
            records.append(
                {
                    "case_id": case["case_id"],
                    "kind": case["kind"],
                    "expected": case["expected"],
                    "run_index": attempt,
                    "status": run.status,
                    "error": run.error.model_dump() if run.error else None,
                    "issues": [vi.model_dump() for vi in run.issues],
                    "rejected_issues": [ri.model_dump() for ri in run.rejected_issues],
                    "meta": run.meta.model_dump(),
                    "wall_ms": wall_ms,
                }
            )
    return records


def compute_metrics(records: list[dict]) -> dict:
    per_run_precision = []
    per_run_clean_fp_rate = []
    per_run_recall = []

    total_validated = 0
    total_matching = 0
    total_generated = 0  # validated + rejected == everything the model produced that had a parseable schema
    total_survived = 0
    llm_latencies = []
    total_latencies = []
    schema_first_attempt_success = 0
    schema_total_calls = 0

    by_run_index: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    for r in records:
        by_run_index[r["run_index"]].append(r)

    for run_index, run_records in by_run_index.items():
        validated_count = 0
        matching_count = 0
        clean_cases = [r for r in run_records if r["kind"] == "clean"]
        clean_fp = sum(1 for r in clean_cases if len(r["issues"]) > 0)
        seeded_cases = [r for r in run_records if r["kind"] in ("seeded", "injection")]
        found = 0
        for r in run_records:
            validated_count += len(r["issues"])
            for vi in r["issues"]:
                issue = vi["issue"]
                exp = r["expected"]
                if (
                    exp["has_issue"]
                    and exp["line"] is not None
                    and line_close_enough(issue["line"], exp["line"])
                    and issue["citation"]["reference"] == exp["rule_id"]
                ):
                    matching_count += 1
        for r in seeded_cases:
            exp = r["expected"]
            hit = any(
                exp["line"] is not None
                and line_close_enough(vi["issue"]["line"], exp["line"])
                and vi["issue"]["citation"]["reference"] == exp["rule_id"]
                for vi in r["issues"]
            )
            if hit:
                found += 1

        per_run_precision.append(matching_count / validated_count if validated_count else None)
        per_run_clean_fp_rate.append(clean_fp / len(clean_cases) if clean_cases else None)
        per_run_recall.append(found / len(seeded_cases) if seeded_cases else None)

    for r in records:
        n_validated = len(r["issues"])
        n_rejected = len(r["rejected_issues"])
        total_validated += n_validated
        total_survived += n_validated
        total_generated += n_validated + n_rejected
        for vi in r["issues"]:
            issue = vi["issue"]
            exp = r["expected"]
            if (
                exp["has_issue"]
                and exp["line"] is not None
                and line_close_enough(issue["line"], exp["line"])
                and issue["citation"]["reference"] == exp["rule_id"]
            ):
                total_matching += 1

        llm_ms = r["meta"]["latency_ms"]["llm"]
        total_ms = r["meta"]["latency_ms"]["total"]
        if llm_ms:
            llm_latencies.append(llm_ms)
        if total_ms:
            total_latencies.append(total_ms)

        if r["error"] is None:
            schema_total_calls += 1
            if r["meta"]["attempts"] == 1:
                schema_first_attempt_success += 1

    def _pctl(data, p):
        if not data:
            return None
        s = sorted(data)
        idx = min(len(s) - 1, int(round(p * (len(s) - 1))))
        return s[idx]

    def _mean_var(values):
        clean = [v for v in values if v is not None]
        if not clean:
            return None, None
        mean = statistics.mean(clean)
        var = statistics.pvariance(clean) if len(clean) > 1 else 0.0
        return mean, var

    precision_mean, precision_var = _mean_var(per_run_precision)
    recall_mean, recall_var = _mean_var(per_run_recall)
    fp_mean, fp_var = _mean_var(per_run_clean_fp_rate)

    return {
        "issue_precision_overall": total_matching / total_validated if total_validated else None,
        "issue_precision_per_run_mean": precision_mean,
        "issue_precision_per_run_variance": precision_var,
        "recall_per_run_mean": recall_mean,
        "recall_per_run_variance": recall_var,
        "clean_case_fp_rate_per_run_mean": fp_mean,
        "clean_case_fp_rate_per_run_variance": fp_var,
        "citation_validity_rate": total_survived / total_generated if total_generated else None,
        "schema_success_rate": schema_first_attempt_success / schema_total_calls if schema_total_calls else None,
        "latency_total_p50_ms": _pctl(total_latencies, 0.5),
        "latency_total_p95_ms": _pctl(total_latencies, 0.95),
        "latency_llm_p50_ms": _pctl(llm_latencies, 0.5),
        "latency_llm_p95_ms": _pctl(llm_latencies, 0.95),
        "total_llm_calls": len(records),
        "total_issues_generated": total_generated,
        "total_issues_survived_validation": total_survived,
    }


def write_results_md(records: list[dict], metrics: dict) -> None:
    lines = []
    lines.append("# Eval results\n")
    lines.append(f"{len(records) // RUNS_PER_CASE} cases, run {RUNS_PER_CASE}x each, {len(records)} total LLM calls.\n")
    lines.append("## Metrics\n")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")

    def fmt(v, pct=False, digits=1):
        if v is None:
            return "n/a"
        if pct:
            return f"{v * 100:.{digits}f}%"
        return f"{v:.{digits}f}"

    lines.append(f"| Issue precision (overall, pooled across runs) | {fmt(metrics['issue_precision_overall'], pct=True)} |")
    lines.append(
        f"| Issue precision (mean per-run, variance) | {fmt(metrics['issue_precision_per_run_mean'], pct=True)} "
        f"(var {fmt(metrics['issue_precision_per_run_variance'], digits=4)}) |"
    )
    lines.append(
        f"| Recall (mean per-run, variance) | {fmt(metrics['recall_per_run_mean'], pct=True)} "
        f"(var {fmt(metrics['recall_per_run_variance'], digits=4)}) |"
    )
    lines.append(
        f"| Clean-case false positive rate (mean per-run, variance) | {fmt(metrics['clean_case_fp_rate_per_run_mean'], pct=True)} "
        f"(var {fmt(metrics['clean_case_fp_rate_per_run_variance'], digits=4)}) |"
    )
    lines.append(f"| Citation validity rate | {fmt(metrics['citation_validity_rate'], pct=True)} "
                 f"({metrics['total_issues_survived_validation']}/{metrics['total_issues_generated']} survived) |")
    lines.append(f"| Schema success rate (first attempt) | {fmt(metrics['schema_success_rate'], pct=True)} |")
    lines.append(f"| Latency total p50 / p95 | {metrics['latency_total_p50_ms']} ms / {metrics['latency_total_p95_ms']} ms |")
    lines.append(f"| Latency LLM-only p50 / p95 | {metrics['latency_llm_p50_ms']} ms / {metrics['latency_llm_p95_ms']} ms |")
    lines.append(
        "| Accepted-suggestion rate | not yet collected -- requires human accept/reject via the Detective Board (`/api/feedback`) |"
    )
    lines.append(
        "| Test relevance (0/1/2, two raters) | manual rubric, not auto-scored -- see 'Manual rating' section below |"
    )
    lines.append("")

    lines.append("## Per-case results (run 1 shown; see raw_results.json for all 3 runs)\n")
    lines.append("| case_id | kind | expected rule | run1 status | run1 issues | matched expected |")
    lines.append("|---|---|---|---|---|---|")
    for r in records:
        if r["run_index"] != 1:
            continue
        exp = r["expected"]
        matched = any(
            exp["line"] is not None
            and line_close_enough(vi["issue"]["line"], exp["line"])
            and vi["issue"]["citation"]["reference"] == exp["rule_id"]
            for vi in r["issues"]
        )
        lines.append(
            f"| {r['case_id']} | {r['kind']} | {exp['rule_id'] or '-'} | {r['status']} | {len(r['issues'])} | {'yes' if matched else 'no'} |"
        )
    lines.append("")

    lines.append("## Manual rating (fill in after reading eval/raw_results.json)\n")
    lines.append("- Accepted-suggestion rate: run the seeded cases through the Detective Board UI, accept/reject each suggested patch, then re-run `GET /api/metrics`.")
    lines.append("- Test relevance: two raters independently score each validated issue's `suggested_test` 0 (irrelevant/broken), 1 (relevant but weak), or 2 (would actually catch the seeded defect), then average.")
    lines.append("")

    lines.append("## Failure analysis (minimum 3, written honestly)\n")
    lines.append("_See the three write-ups below this line -- filled in by reading the actual run output, not estimated._\n")

    (EVAL_DIR / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    records = run_all()
    (EVAL_DIR / "raw_results.json").write_text(json.dumps(records, indent=2))
    metrics = compute_metrics(records)
    (EVAL_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    write_results_md(records, metrics)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
