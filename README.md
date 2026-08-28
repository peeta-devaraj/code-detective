# Code Detective

Repository-aware code review explainer. Takes one diff against a small Python
project, checks it against that project's fixed rulebook and existing code
patterns, and produces a grounded, cited explanation of any issue -- with a
suggested patch and test -- reasoning entirely on a local LLM with no code
leaving the machine by default.

Every claim the system displays carries a citation that is **machine verified
after generation** (`detective/validate.py`). An issue the model invents
without a real, quotable source is rejected before it reaches the UI, and the
rejection is shown, not hidden.

## Quickstart

```bash
# 1. Preflight (see PREFLIGHT.md for the recorded run on this machine)
ollama create code-detective -f Modelfile
OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 OLLAMA_KEEP_ALIVE=30m ollama serve

# 2. Python env
py -3.11 -m venv .venv
.venv/Scripts/pip install -e .[dev]

# 3. Run the CLI end to end on a seeded case
.venv/Scripts/python -m detective.pipeline --repo flaskcart --case flaskcart-001

# 4. Or run the full app
.venv/Scripts/python -m uvicorn detective.api:app --port 8000
# open http://localhost:8000
```

## Repository layout

See `CLAUDE_CODE_CONTEXT.md` section 5 for the intended layout; the as-built
tree matches it. Key entry points:

- `detective/pipeline.py` -- orchestrates every stage, runnable standalone.
- `detective/validate.py` -- the citation validator, the technical core.
- `rules/rulebook.json` -- the 8 starter rules (section 13).
- `repos/<slug>/` -- 3 self-authored demo repos, each with real git history
  and a `cases.json` (9 seeded issues + 6 clean changes + 1 prompt-injection
  case, spread across all 8 rules).
- `eval/` -- 16 cases, run 3x each, metrics in `eval/RESULTS.md`.
- `web/` -- the Detective Board UI (static, no build step).

## Testing

```bash
.venv/Scripts/python -m pytest -q
```

Most tests are pure/offline (fixtures in `tests/fixtures/`). A handful in
`tests/test_pipeline.py` and `tests/test_api.py` hit the live local model and
are skipped automatically if Ollama isn't reachable.

## Reviewing a real local repo

Beyond the 3 locked demo repos, you can point it at any git repo you already
have cloned on this machine:

```bash
.venv/Scripts/python -m detective.pipeline --repo-path "C:\path\to\your\repo"
# or specify refs explicitly:
.venv/Scripts/python -m detective.pipeline --repo-path "C:\path\to\your\repo" --base-ref HEAD~1 --head-ref HEAD
```

Same thing in the UI: click "Local Repo", paste a path, "Check path" to
validate it first, then "Review this". Defaults to reviewing your
**uncommitted working-tree changes** against `HEAD`.

For a ready-made demo of this path, `../custom-demo-repos/` has 3 realistic,
self-authored, multi-file projects (a warehouse inventory service, an auth
gateway, and a batch ETL pipeline) with 17 verified cases across every rule
in the rulebook -- see `../custom-demo-repos/DEMO_CASES.md` for exact
base/head SHAs to paste into the "Local Repo" panel.

This deliberately only accepts a local filesystem path -- never a git URL to
clone, never an uploaded archive -- so it doesn't introduce a new
remote-fetch or untrusted-archive attack surface; see `RAI_CHECKLIST.md` and
`DECISIONS.md` for the guardrails (path validation, file-count/size caps).

## Non-goals

Not a whole-repo auditor (reviews one diff at a time, same as the locked
demo repos), not a chatbot, never executes analysed code, no embeddings (the
rulebook is small and fixed; tag matching is exact and explainable). See
`CLAUDE_CODE_CONTEXT.md` section 2 -- note the original spec's "not an
arbitrary-repo upload tool" non-goal was deliberately relaxed for local
paths only; see the "Reviewing a real local repo" section above and
`DECISIONS.md` for why that's a materially different, lower-risk thing than
what section 2 was actually guarding against (a stranger's untrusted upload
over a network).

## Key decisions

Every default taken and every feature cut is logged, one line each, in
`DECISIONS.md`. Preflight numbers (model pull, GPU residency, latency
baseline) are in `PREFLIGHT.md`.
