# Decisions log

One line per default taken or feature cut. Append, do not rewrite history.

- [2026-08-28] Backend framework: FastAPI + uvicorn (section 19 default).
- [2026-08-28] Frontend: single static HTML/JS/CSS via FastAPI StaticFiles, Tailwind CDN (section 19 default).
- [2026-08-28] Third linter: ruff installed alongside flake8/bandit; pylint explicitly excluded (NFR5, C8).
- [2026-08-28] Hosted fallback provider: Google Gemini free tier, reserved for FR10/Extended Mode, not wired until Day 2 (section 19 default).
- [2026-08-28] Rulebook size: 8 rules per section 13 draft, to be authored verbatim then repo-flavoured.
- [2026-08-28] Persistence: SQLite via stdlib sqlite3, WAL mode (section 19 default).
- [2026-08-28] Diff context: 3 lines in diff generation, 20 lines either side in prompt window (section 19 default).
- [2026-08-28] Run mode: synchronous request/response, no job queue (section 19 default).
- [2026-08-28] Python: 3.11 venv (`py -3.11 -m venv .venv`) — the `python` on PATH pointed at an unrelated tool's venv with no pip; used the `py` launcher instead to avoid touching global state.
- [2026-08-28] GPU: did not drop to Q3_K_L quantisation or shrink prompt context despite partial (82%) GPU residency, because the measured p95 latency (14.3s) already clears the 45s NFR4 gate by a wide margin. See PREFLIGHT.md section 4.
- [2026-08-28] Ollama server started with `OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 OLLAMA_KEEP_ALIVE=30m` for the remainder of the build; must be started this way (not bare `ollama serve`) for `/api/health` checks and the app to see 30-minute keep-alive.
- [2026-08-28] Rule retrieval (`detective/rulebook.py`) tokenizes only the effective changed lines (added, or context lines when a hunk is pure deletion) plus the enclosing symbol name -- not the whole file. Found via a real false positive: tokenizing the whole `after_code` let an unrelated `del` elsewhere in the file retrieve R3 for an unrelated added function. Fixed in `detective/pipeline.py::_run_single_file`.
- [2026-08-28] Citation validator (section 9) V1 accepts a line in `context_lines` (not just `added_lines`), flagged `context_line`, to support real bugs introduced by a pure deletion (nothing added, e.g. removing an existence check). `detective/prompt.py::effective_changed_lines` mirrors this so the model is shown a line it's actually allowed to cite.
- [2026-08-28] Extended Mode (FR11) cut per the section 16 cut-line ordering: not implemented within the time budget. Off by default per config, so nothing regresses; see RAI_CHECKLIST.md.
- [2026-08-28] Test relevance (0/1/2 manual rubric) and accepted-suggestion rate are left for a human pass through the Detective Board UI -- both require a person, not something the eval harness can score itself. Placeholders documented in `eval/RESULTS.md`.
- [2026-08-28] User asked to raise the context window post-Checkpoint-A. Tested 8192/16384/32768; latency barely moves (p95 stays ~14-15s at all three), so raised to 32768, the model's actual trained ceiling (`ollama show` reports `context length 32768`), rather than an arbitrary smaller number. See PREFLIGHT.md. `DETECTIVE_MAX_PROMPT_TOKENS` and prompt window sizes raised to use the extra room.
