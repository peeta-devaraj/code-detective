# Submission: Code Detective

**Subtopic:** T5.3 Repository-Aware Code Review Explainer (Software Engineering, difficulty 5/5)

## One-line pitch

A code reviewer that only speaks when it can prove it: every finding cites a
real rule or a real line in the repo, and the citation is machine-verified
after generation, not trusted from the model.

## What it does

Takes one diff against a small Python project, checks it against that
project's fixed rulebook and existing code patterns, and produces a grounded,
cited explanation of any issue -- with a suggested patch and a test that would
catch it -- reasoning entirely on a local LLM (Qwen2.5-Coder-7B via Ollama)
with no code leaving the machine by default.

## What makes it different from "an LLM reviews your PR"

The citation validator (`detective/validate.py`). Every issue the model
produces goes through six deterministic checks before it can reach the UI:
the line is really in the diff, the cited rule was actually retrieved for
this run, a code citation resolves to a real symbol/line in the repo, and the
quoted text is a verbatim substring of the thing it claims to quote. Anything
that fails is suppressed and counted, not shown -- and that suppression is
demoed live, not just claimed in a slide.

## Architecture

See `architecture.mermaid` (matches the code as built).

## Numbers

See `eval/RESULTS.md` -- 16 cases (9 seeded across 8 rules, 6 clean, 1 prompt
injection), each run 3x. Precision, recall, clean-case false positive rate,
citation validity rate, schema success rate, and latency p50/p95 are all
measured, not estimated.

## Local Repo demo material

`../custom-demo-repos/` has 3 realistic, self-authored, multi-file projects
(warehouse inventory, auth gateway, batch ETL) with 17 cases across every
rule in the rulebook, each verified live against the running pipeline --
see `../custom-demo-repos/DEMO_CASES.md`. Use these instead of the tiny
locked demo repos when a judge wants to see the tool work on something that
looks like a real codebase, not a toy.

## Demo runbook

See `CLAUDE_CODE_CONTEXT.md` section 18 for the full 3-minute script. Short
version: seeded R3 case with the connector, Before/After replay clearing the
flag, Judge Challenge Mode on a judge's own snippet, then the numbers slide
naming one honest failure case before anyone finds it.

## Responsible AI

`RAI_CHECKLIST.md` -- every box ticked with a pointer to the evidence.

## What we cut, and why

`DECISIONS.md` -- every default taken and every feature cut, one line each,
with the reasoning. Extended Mode (FR11) was the one substantive cut, per the
section 16 cut-line ordering; it was never wired up, so nothing regresses --
Extended Mode is off by default and unimplemented, not off-by-default-but-buggy.

## Known limitations (named up front, not discovered by a judge)

- Cross-file reasoning: the citation validator and prompt window are built
  around one changed file at a time. A bug that only manifests across two
  files won't be caught.
- 8192-token context: precedent/rulebook sections get trimmed under budget
  pressure (see `detective/prompt.py`'s reduction ladder); this is logged in
  `meta.reductions_applied` on the run, not silent.
- Test relevance and accepted-suggestion rate need a human pass through the
  Detective Board UI; the eval harness can't self-score those two metrics.
