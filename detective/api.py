"""FastAPI app + static mount. Section 10."""
from __future__ import annotations

import json
import statistics
from pathlib import Path

import git
import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from detective import store
from detective.config import (
    DETECTIVE_BACKEND,
    DETECTIVE_MODEL,
    MAX_DIFF_FILES,
    MAX_DIFF_LINES,
    MAX_DIFF_TEXT_BYTES,
    OLLAMA_HOST,
    REPO_ROOT,
    REPOS_DIR,
)
from detective.diffing import validate_custom_repo_path
from detective.models import ReviewRun
from detective.pipeline import run_review
from detective.rulebook import load_rulebook

app = FastAPI(title="Code Detective")
store.init_db()


class ReviewRequest(BaseModel):
    mode: str
    repo_slug: str | None = None
    case_id: str | None = None
    repo_path: str | None = None
    base_ref: str | None = None
    head_ref: str | None = None
    diff_text: str | None = None


class FeedbackRequest(BaseModel):
    run_id: str
    issue_index: int
    verdict: str
    note: str | None = None


def _repo_display_name(slug: str) -> str:
    return slug.replace("-", " ").replace("_", " ").title()


@app.get("/api/health")
def health():
    model_ready = False
    try:
        resp = requests.post(
            f"{OLLAMA_HOST}/api/generate",
            json={"model": DETECTIVE_MODEL, "prompt": "ping", "stream": False, "options": {"num_predict": 1}},
            timeout=5,
        )
        model_ready = resp.status_code == 200
    except requests.RequestException:
        model_ready = False
    return {
        "backend": DETECTIVE_BACKEND,
        "model": DETECTIVE_MODEL,
        "model_ready": model_ready,
        "version": "0.1.0",
    }


@app.get("/api/rulebook")
def get_rulebook():
    """The fixed 8-rule rulebook (rules/rulebook.json), verbatim -- so the UI
    can show a rule's real title/rationale/text instead of a bare rule id."""
    return load_rulebook()


@app.get("/api/repos")
def list_repos():
    repos = []
    for repo_dir in sorted(REPOS_DIR.iterdir()):
        if not repo_dir.is_dir():
            continue
        cases_file = repo_dir / "cases.json"
        source = repo_dir / "repo"
        if not cases_file.exists() or not source.is_dir():
            continue
        file_count = sum(1 for _ in source.rglob("*.py") if ".git" not in _.parts)
        repos.append(
            {
                "slug": repo_dir.name,
                "name": _repo_display_name(repo_dir.name),
                "description": f"Self-authored demo repo with {file_count} Python file(s)",
                "file_count": file_count,
            }
        )
    return repos


@app.get("/api/repos/{slug}/cases")
def list_cases(slug: str):
    cases_file = REPOS_DIR / slug / "cases.json"
    if not cases_file.exists():
        raise HTTPException(status_code=404, detail=f"unknown repo '{slug}'")
    cases = json.loads(cases_file.read_text())
    return [
        {"case_id": c["case_id"], "title": c["title"], "has_fix": c.get("fixed_sha") is not None}
        for c in cases
    ]


def _load_case(repo_slug: str, case_id: str) -> dict:
    cases_file = REPOS_DIR / repo_slug / "cases.json"
    if not cases_file.exists():
        raise HTTPException(status_code=404, detail=f"unknown repo '{repo_slug}'")
    cases = json.loads(cases_file.read_text())
    case = next((c for c in cases if c["case_id"] == case_id), None)
    if case is None:
        raise HTTPException(status_code=404, detail=f"unknown case '{case_id}' in repo '{repo_slug}'")
    return case


@app.post("/api/review")
def post_review(body: ReviewRequest):
    if body.mode == "seeded":
        if not body.repo_slug or not body.case_id:
            raise HTTPException(status_code=400, detail="seeded mode requires repo_slug and case_id")
        case = _load_case(body.repo_slug, body.case_id)
        run = run_review(
            "seeded",
            repo_slug=body.repo_slug,
            case_id=body.case_id,
            base_sha=case["base_sha"],
            head_sha=case["head_sha"],
        )
    elif body.mode == "pasted":
        diff_text = body.diff_text or ""
        if len(diff_text.encode("utf-8")) > MAX_DIFF_TEXT_BYTES:
            raise HTTPException(status_code=413, detail=f"diff_text exceeds {MAX_DIFF_TEXT_BYTES} bytes")
        if len(diff_text.splitlines()) > MAX_DIFF_LINES:
            raise HTTPException(status_code=413, detail=f"diff_text exceeds {MAX_DIFF_LINES} lines")
        file_marker_count = diff_text.count("+++ ")
        if file_marker_count > MAX_DIFF_FILES:
            raise HTTPException(status_code=413, detail=f"diff_text exceeds {MAX_DIFF_FILES} files")
        try:
            run = run_review("pasted", diff_text=diff_text)
        except ValueError as exc:
            from datetime import datetime, timezone
            from uuid import uuid4

            from detective.models import RunError, StructuredDiff

            run = ReviewRun(
                run_id=str(uuid4()),
                created_at=datetime.now(timezone.utc).isoformat(),
                mode="pasted",
                diff=StructuredDiff(source="pasted", files=[], raw_diff=diff_text),
                status="error",
                error=RunError(code="DIFF_PARSE_FAILED", message=str(exc)),
            )
    elif body.mode == "custom":
        if not body.repo_path:
            raise HTTPException(status_code=400, detail="custom mode requires repo_path")
        try:
            validate_custom_repo_path(body.repo_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        run = run_review(
            "custom",
            repo_path=body.repo_path,
            base_ref=body.base_ref or "HEAD",
            head_ref=body.head_ref or "WORKING_TREE",
        )
    else:
        raise HTTPException(status_code=400, detail="mode must be 'seeded', 'pasted', or 'custom'")

    store.save_run(run)
    return run


@app.post("/api/custom-repo/check")
def check_custom_repo(body: dict):
    """Validate a local repo path before running a review against it -- lets
    the UI show a clear error (not found / not git / too many files) without
    paying for a full pipeline run first."""
    repo_path = body.get("repo_path", "")
    try:
        resolved = validate_custom_repo_path(repo_path)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"ok": False, "detail": str(exc)})
    try:
        repo = git.Repo(resolved)
        current_branch = repo.active_branch.name if not repo.head.is_detached else repo.head.commit.hexsha[:8]
        dirty = repo.is_dirty(untracked_files=False)
    except Exception:
        current_branch = None
        dirty = None
    return {
        "ok": True,
        "resolved_path": str(resolved),
        "current_ref": current_branch,
        "has_uncommitted_changes": dirty,
    }


@app.post("/api/custom-repo/browse")
def browse_custom_repo():
    """Opens a native OS folder picker on the machine running this server,
    and returns the chosen path -- so the Local Repo field can be filled in
    without typing a path by hand. Only meaningful (and only safe) because
    this app is local-only by design: the browser and this server are
    always the same machine, the same user, per the project's offline-first
    posture (see RAI_CHECKLIST.md). A plain browser file input can never do
    this itself -- browsers never expose a selected folder's real absolute
    path to page JS, only its name, so the picker has to run server-side.
    Defined as a regular (sync) function so Starlette runs it in its
    threadpool, not on the main event loop -- the native dialog blocks
    until the user picks something or cancels."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        raise HTTPException(status_code=501, detail="tkinter is not available on this machine's Python install")

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        selected = filedialog.askdirectory(parent=root, title="Select a local git repo")
    finally:
        root.destroy()
    return {"path": selected or None}


@app.post("/api/review/{run_id}/replay")
def post_replay(run_id: str):
    original = store.load_run(run_id)
    if original is None:
        raise HTTPException(status_code=404, detail="unknown run_id")
    if original.mode != "seeded" or not original.case_id:
        raise HTTPException(status_code=400, detail="replay is only available for seeded runs")

    repo_slug = _infer_repo_slug(original)
    case = _load_case(repo_slug, original.case_id)
    if not case.get("fixed_sha"):
        raise HTTPException(status_code=400, detail="this case has no fixed_sha to replay")

    run = run_review(
        "replay",
        repo_slug=repo_slug,
        case_id=original.case_id,
        base_sha=case["base_sha"],
        head_sha=case["fixed_sha"],
    )
    store.save_run(run)
    return run


def _infer_repo_slug(run: ReviewRun) -> str:
    for repo_dir in REPOS_DIR.iterdir():
        cases_file = repo_dir / "cases.json"
        if not cases_file.exists():
            continue
        cases = json.loads(cases_file.read_text())
        if any(c["case_id"] == run.case_id for c in cases):
            return repo_dir.name
    raise HTTPException(status_code=404, detail="could not infer repo for this run's case_id")


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = store.load_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="unknown run_id")
    return run


@app.post("/api/feedback")
def post_feedback(body: FeedbackRequest):
    if body.verdict not in ("accept", "reject"):
        raise HTTPException(status_code=400, detail="verdict must be 'accept' or 'reject'")
    store.save_feedback(body.run_id, body.issue_index, body.verdict, body.note)
    return {"ok": True}


@app.get("/api/metrics")
def get_metrics():
    return store.feedback_metrics()


_WEB_DIR = REPO_ROOT / "web"
if _WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_WEB_DIR), html=True), name="web")
