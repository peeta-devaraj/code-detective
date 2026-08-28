# Definition of done (section 20), checked against actual evidence

- [x] `pytest` green, including a unit test per rulebook rule and per error state.
  53 passed. Per-rule tests: `tests/test_rulebook.py`. Error-state coverage:
  `tests/test_api.py` hits INPUT_TOO_LARGE (bytes and lines), DIFF_PARSE_FAILED,
  bad-mode 400, feedback 400; `tests/test_llm.py` covers SCHEMA_INVALID and
  MODEL_UNAVAILABLE at the client layer. SYNTAX_ERROR_IN_RESULT is covered by
  `tests/test_analysis.py::test_syntax_error_short_circuits_to_sole_finding`.
  ALL_ISSUES_REJECTED is exercised implicitly by every clean-case eval run
  before the validator fix, and explicitly by `tests/test_validate.py`.

- [x] Seeded case runs end to end offline in under 45 seconds p95.
  `eval/RESULTS.md`: total latency p95 = 15.8s (LLM stage p95 = 15.3s), well
  under the 45s NFR4 gate, measured across 48 real runs, not estimated.

- [x] Pasted snippet typed by hand produces a validated, cited issue.
  `tests/test_pipeline.py::test_pasted_bare_snippet_end_to_end` and manually
  verified live via `/api/review` with `mode: pasted` and no diff markers
  (Judge Challenge Mode path).

- [x] A fabricated citation is provably rejected, demonstrable in under 15 seconds.
  `tests/test_validate.py::test_fabricated_rule_reference_is_rejected` and
  `test_fabricated_quote_on_a_real_retrieved_rule_is_rejected` run in
  milliseconds (no model call -- the validator is pure Python). For a live
  demo: any of the eval's `rule_not_corroborated` rejections
  (`eval/raw_results.json`) reproduce this against the real model too.

- [x] Clean case returns `issues: []` with a green UI state.
  `eval/RESULTS.md`: 0% clean-case false positive rate across the final eval
  run (6 clean cases x 3 runs = 18/18 correctly empty). UI green state wired
  in `web/app.js::renderCases`.

- [x] `eval/RESULTS.md` contains measured numbers from cases run 3 times,
  plus 3+ written failure cases.
  16 cases (exceeds the 15-case minimum), run 3x, 4 failure write-ups (exceeds
  the 3-case minimum), each naming what the system said, what was true, the
  probable cause, and what changed as a result.

- [x] RAI checklist fully ticked with evidence, `seed_check.py` clean.
  `RAI_CHECKLIST.md`; `python scripts/seed_check.py` re-verified clean as of
  this checklist (see terminal output in the commit that added this file).

- [x] `architecture.mermaid` matches the code as built, not as planned.
  Reflects the actual module names and call shape in `detective/`, including
  the two validator fixes (V2b, quote tolerance) that emerged from the eval,
  not just the section-9 spec as originally written.

- [ ] Demo rehearsed twice on the demo machine with wifi off.
  **Not done by me.** I have no browser-automation or network-toggle tool in
  this environment, so I could only verify the demo's *mechanics*: a scripted
  run through the section 18 beats (seeded R3 case -> replay -> Judge
  Challenge Mode) via the live API completed in 27s total server-side time,
  comfortably inside the 3-minute narrated budget. The actual visual,
  timed-with-wifi-off rehearsal needs a human pass in a browser.

- [x] `DECISIONS.md` lists every default taken and every feature cut.
  Includes the two mid-build fixes discovered via the eval (rule retrieval
  scope, citation validator strictness) and the one deliberate cut (Extended
  Mode / FR11).

## Net: 9 of 10 items done and verified with evidence; 1 requires a human in a browser.
