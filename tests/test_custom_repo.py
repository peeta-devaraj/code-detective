"""Custom (user-supplied local path) repo support -- the arbitrary-repo path
added on top of the original spec's 3 locked demo repos. Section 2's original
non-goal ("not an arbitrary-repo upload tool") is deliberately relaxed here,
scoped to a path the user already has cloned locally -- never a URL clone,
never a zip extraction, so no new remote-fetch or untrusted-archive surface
is introduced."""
import pytest
import requests
from fastapi.testclient import TestClient
from git import Repo

from detective.api import app
from detective.config import OLLAMA_HOST, REPOS_DIR
from detective.diffing import structured_diff_from_custom_repo, validate_custom_repo_path
from detective.pipeline import run_review

client = TestClient(app)


def _model_available() -> bool:
    try:
        requests.get(f"{OLLAMA_HOST}/api/tags", timeout=2)
        return True
    except requests.RequestException:
        return False


@pytest.fixture
def custom_repo(tmp_path):
    repo_dir = tmp_path / "myproject"
    repo_dir.mkdir()
    repo = Repo.init(repo_dir)
    repo.config_writer().set_value("user", "email", "t@t.com").release()
    repo.config_writer().set_value("user", "name", "T").release()
    (repo_dir / "app.py").write_text(
        "def safe_call(fn, *args):\n"
        "    try:\n"
        "        return fn(*args)\n"
        "    except ValueError:\n"
        "        return None\n"
    )
    repo.git.add(A=True)
    repo.git.commit(m="init")
    return repo_dir


def test_validate_rejects_nonexistent_path():
    with pytest.raises(ValueError, match="not a directory"):
        validate_custom_repo_path(str(REPOS_DIR / "definitely-does-not-exist"))


def test_validate_rejects_non_git_directory(tmp_path):
    plain_dir = tmp_path / "not_a_repo"
    plain_dir.mkdir()
    with pytest.raises(ValueError, match="not a git repository"):
        validate_custom_repo_path(str(plain_dir))


def test_validate_rejects_locked_demo_repo_alias():
    with pytest.raises(ValueError, match="locked demo repos"):
        validate_custom_repo_path(str(REPOS_DIR / "flaskcart" / "repo"))


def test_validate_accepts_a_real_local_repo(custom_repo):
    resolved = validate_custom_repo_path(str(custom_repo))
    assert resolved == custom_repo.resolve()


def test_working_tree_diff_picks_up_uncommitted_change(custom_repo):
    (custom_repo / "app.py").write_text(
        "def safe_call(fn, *args):\n"
        "    try:\n"
        "        return fn(*args)\n"
        "    except:\n"
        "        return None\n"
    )
    sd = structured_diff_from_custom_repo(str(custom_repo), base_ref="HEAD")
    f = sd.files[0]
    assert sd.source == "custom"
    assert "except:" in f.after_code
    assert f.added_lines  # the bare except line should show as added


def test_committed_diff_between_two_shas(custom_repo):
    repo = Repo(custom_repo)
    base_sha = repo.head.commit.hexsha
    (custom_repo / "app.py").write_text(
        "def safe_call(fn, *args):\n"
        "    try:\n"
        "        return fn(*args)\n"
        "    except:\n"
        "        return None\n"
    )
    repo.git.add(A=True)
    repo.git.commit(m="widen exception handling")
    head_sha = repo.head.commit.hexsha
    sd = structured_diff_from_custom_repo(str(custom_repo), base_ref=base_sha, head_ref=head_sha)
    assert sd.source == "custom"
    assert sd.files[0].added_lines


def test_check_endpoint_reports_status(custom_repo):
    resp = client.post("/api/custom-repo/check", json={"repo_path": str(custom_repo)})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["has_uncommitted_changes"] is False


def test_check_endpoint_rejects_bad_path():
    resp = client.post("/api/custom-repo/check", json={"repo_path": "Z:\\nope\\nope"})
    assert resp.status_code == 400


@pytest.mark.skipif(not _model_available(), reason="ollama not reachable")
def test_custom_review_end_to_end_finds_bare_except(custom_repo):
    (custom_repo / "app.py").write_text(
        "def safe_call(fn, *args):\n"
        "    try:\n"
        "        return fn(*args)\n"
        "    except:\n"
        "        return None\n"
    )
    run = run_review("custom", repo_path=str(custom_repo), base_ref="HEAD")
    assert run.status == "ok"
    assert any(i.issue.citation.reference == "R4" for i in run.issues)


@pytest.mark.skipif(not _model_available(), reason="ollama not reachable")
def test_custom_review_via_api(custom_repo):
    (custom_repo / "app.py").write_text(
        "def safe_call(fn, *args):\n"
        "    try:\n"
        "        return fn(*args)\n"
        "    except:\n"
        "        return None\n"
    )
    resp = client.post("/api/review", json={"mode": "custom", "repo_path": str(custom_repo)})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
