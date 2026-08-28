import json
from pathlib import Path

from detective.models import AnalysisFindings, ReviewRun, StructuredDiff

FIXTURES = Path(__file__).parent / "fixtures"


def test_structured_diff_fixture_matches_contract():
    data = json.loads((FIXTURES / "structured_diff_example.json").read_text())
    diff = StructuredDiff.model_validate(data)
    assert diff.files[0].enclosing_symbol == "delete_item"
    assert diff.files[0].added_lines == [47, 48, 49]


def test_analysis_findings_fixture_matches_contract():
    data = json.loads((FIXTURES / "analysis_findings_example.json").read_text())
    findings = [AnalysisFindings.model_validate(item) for item in data]
    assert findings[0].findings[0].tool == "flake8"
    assert findings[0].findings[1].in_diff is False


def test_review_run_fixture_matches_contract():
    data = json.loads((FIXTURES / "review_run_example.json").read_text())
    run = ReviewRun.model_validate(data)
    assert run.status == "ok"
    assert run.issues[0].issue.citation.reference == "R3"
    assert run.rejected_issues[0].reason == "rule_not_retrieved"
