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
