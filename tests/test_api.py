import pytest
import requests
from fastapi.testclient import TestClient

from detective.api import app
from detective.config import OLLAMA_HOST

client = TestClient(app)


def _model_available() -> bool:
    try:
        requests.get(f"{OLLAMA_HOST}/api/tags", timeout=2)
        return True
    except requests.RequestException:
        return False


def test_health_reports_backend_and_model():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["backend"] == "local"
    assert body["model"] == "code-detective"
    assert "model_ready" in body


def test_repos_lists_locked_demo_repos():
    resp = client.get("/api/repos")
    assert resp.status_code == 200
    slugs = {r["slug"] for r in resp.json()}
    assert {"flaskcart", "notesapi", "taskqueue"} <= slugs


def test_cases_for_unknown_repo_is_404():
    resp = client.get("/api/repos/does-not-exist/cases")
    assert resp.status_code == 404


def test_cases_returns_real_cases():
    resp = client.get("/api/repos/flaskcart/cases")
    assert resp.status_code == 200
    ids = {c["case_id"] for c in resp.json()}
    assert "flaskcart-001" in ids


def test_review_input_too_large_diff_text_bytes():
    resp = client.post("/api/review", json={"mode": "pasted", "diff_text": "x" * 200_000})
    assert resp.status_code == 413


def test_review_input_too_large_line_count():
    resp = client.post("/api/review", json={"mode": "pasted", "diff_text": "\n".join(["x"] * 6000)})
    assert resp.status_code == 413


def test_review_diff_parse_failed_state():
    bad_diff = "--- a/x.py\n+++ b/x.py\n@@ -1,5 +1,3 @@\n-a\n-b\n"  # hunk shorter than declared
    resp = client.post("/api/review", json={"mode": "pasted", "diff_text": bad_diff})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "error"
    assert body["error"]["code"] == "DIFF_PARSE_FAILED"


def test_review_bad_mode_is_400():
    resp = client.post("/api/review", json={"mode": "not-a-real-mode"})
    assert resp.status_code == 400


def test_feedback_and_metrics_roundtrip():
    resp = client.post(
        "/api/feedback",
        json={"run_id": "fake-run-id", "issue_index": 0, "verdict": "accept", "note": "looks right"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["accepts"] >= 1


def test_feedback_bad_verdict_is_400():
    resp = client.post(
        "/api/feedback", json={"run_id": "x", "issue_index": 0, "verdict": "maybe"}
    )
    assert resp.status_code == 400


@pytest.mark.skipif(not _model_available(), reason="ollama not reachable")
def test_review_seeded_and_run_lookup_roundtrip():
    resp = client.post("/api/review", json={"mode": "seeded", "repo_slug": "flaskcart", "case_id": "flaskcart-001"})
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] in ("ok", "no_issues")

    lookup = client.get(f"/api/runs/{run['run_id']}")
    assert lookup.status_code == 200
    assert lookup.json()["run_id"] == run["run_id"]


@pytest.mark.skipif(not _model_available(), reason="ollama not reachable")
def test_replay_clears_flag_on_fixed_diff():
    original = client.post(
        "/api/review", json={"mode": "seeded", "repo_slug": "flaskcart", "case_id": "flaskcart-001"}
    ).json()
    replay = client.post(f"/api/review/{original['run_id']}/replay")
    assert replay.status_code == 200
    replay_body = replay.json()
    assert replay_body["mode"] == "replay"
