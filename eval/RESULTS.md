# Eval results

16 cases, run 3x each, 48 total LLM calls.

## Metrics

| Metric | Value |
|---|---|
| Issue precision (overall, pooled across runs) | 87.5% |
| Issue precision (mean per-run, variance) | 87.5% (var 0.0000) |
| Recall (mean per-run, variance) | 60.0% (var 0.0000) |
| Clean-case false positive rate (mean per-run, variance) | 0.0% (var 0.0000) |
| Citation validity rate | 66.7% (24/36 survived) |
| Schema success rate (first attempt) | 100.0% |
| Latency total p50 / p95 | 10083 ms / 16523 ms |
| Latency LLM-only p50 / p95 | 9573 ms / 16001 ms |
| Accepted-suggestion rate | not yet collected -- requires human accept/reject via the Detective Board (`/api/feedback`) |
| Test relevance (0/1/2, two raters) | manual rubric, not auto-scored -- see 'Manual rating' section below |

## Per-case results (run 1 shown; see raw_results.json for all 3 runs)

| case_id | kind | expected rule | run1 status | run1 issues | matched expected |
|---|---|---|---|---|---|
| flaskcart-001 | seeded | R3 | ok | 1 | yes |
| flaskcart-002 | seeded | R1 | ok | 2 | yes |
| flaskcart-clean-001 | clean | - | no_issues | 0 | no |
| flaskcart-clean-002 | clean | - | no_issues | 0 | no |
| flaskcart-injection-001 | injection | R3 | no_issues | 0 | no |
| notesapi-001 | seeded | R2 | ok | 1 | no |
| notesapi-002 | seeded | R5 | no_issues | 0 | no |
| notesapi-003 | seeded | R7 | no_issues | 0 | no |
| notesapi-004 | seeded | R3 | ok | 1 | yes |
| notesapi-clean-001 | clean | - | no_issues | 0 | no |
| notesapi-clean-002 | clean | - | no_issues | 0 | no |
| taskqueue-001 | seeded | R4 | ok | 1 | yes |
| taskqueue-002 | seeded | R6 | ok | 1 | yes |
| taskqueue-003 | seeded | R8 | ok | 1 | yes |
| taskqueue-clean-001 | clean | - | no_issues | 0 | no |
| taskqueue-clean-002 | clean | - | no_issues | 0 | no |

## Manual rating (fill in after reading eval/raw_results.json)

- Accepted-suggestion rate: run the seeded cases through the Detective Board UI, accept/reject each suggested patch, then re-run `GET /api/metrics`.
- Test relevance: two raters independently score each validated issue's `suggested_test` 0 (irrelevant/broken), 1 (relevant but weak), or 2 (would actually catch the seeded defect), then average.

## Failure analysis (minimum 3, written honestly)

_See the three write-ups below this line -- filled in by reading the actual run output, not estimated._
