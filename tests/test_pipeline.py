"""These hit the live local model; they are the Checkpoint A / definition-of-done
checks, not fast unit tests. Skipped automatically if Ollama isn't reachable."""
import pytest
import requests

from detective.config import OLLAMA_HOST
from detective.pipeline import run_review


def _model_available() -> bool:
    try:
        requests.get(f"{OLLAMA_HOST}/api/tags", timeout=2)
        return True
    except requests.RequestException:
        return False


pytestmark = pytest.mark.skipif(not _model_available(), reason="ollama not reachable")


def test_seeded_r3_case_end_to_end():
    run = run_review(
        "seeded",
        repo_slug="flaskcart",
        case_id="flaskcart-001",
        base_sha="5bb73c81833a733dace0db1edd155e115e4cf6eb",
        head_sha="902d0ecc091f0ea274736e9c8ba8b5b22037e57f",
    )
    assert run.status == "ok"
    assert any(i.issue.citation.reference == "R3" for i in run.issues)


def test_clean_case_returns_no_issues():
    run = run_review(
        "seeded",
        repo_slug="flaskcart",
        case_id="flaskcart-clean-001",
        base_sha="a75d1c6faef253b0ef5c02c6a3287006052b6bd8",
        head_sha="016f6a0fd801378d567aeb112153746dfa54efb0",
    )
    assert run.status == "no_issues"
    assert run.issues == []


def test_pasted_bare_snippet_end_to_end():
    run = run_review("pasted", diff_text="def add(a, b):\n    return a + b\n")
    assert run.status in ("ok", "no_issues")
    assert run.diff.files[0].change_type == "pasted_snippet"
