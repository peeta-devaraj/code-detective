from detective.diffing import structured_diff_from_seeded
from detective.models import Citation, Finding, LLMIssue, RuleMatch
from detective.rulebook import load_rulebook
from detective.validate import validate_all, validate_issue

RULEBOOK = load_rulebook()


def _flaskcart_001_diff():
    return structured_diff_from_seeded(
        "flaskcart",
        "flaskcart-001",
        "5bb73c81833a733dace0db1edd155e115e4cf6eb",
        "902d0ecc091f0ea274736e9c8ba8b5b22037e57f",
    ).files[0]


def test_real_r3_issue_survives_validation():
    file_diff = _flaskcart_001_diff()
    retrieved = [RuleMatch(rule_id="R3", match_reason="tag:delete", score=1)]
    issue = LLMIssue(
        line=20,
        type="rule_violation",
        severity="high",
        description="delete_item deletes without checking existence first.",
        citation=Citation(
            type="rule",
            reference="R3",
            quote="Any function that modifies shared state must check key existence before acting on it.",
        ),
        suggested_patch="if key not in cart:\n    return False\ndel cart[key]",
        suggested_test="def test_delete_missing_key():\n    assert True",
    )
    validated, rejected = validate_all(
        [issue], file_diff, retrieved, RULEBOOK, precedents=[], repo_slug="flaskcart"
    )
    assert rejected == []
    assert len(validated) == 1
    assert "context_line" in validated[0].flags  # line 20 is a context line, not an added line


def test_fabricated_rule_reference_is_rejected():
    file_diff = _flaskcart_001_diff()
    issue = LLMIssue(
        line=20,
        type="defect_risk",
        severity="low",
        description="fabricated",
        citation=Citation(type="rule", reference="R99", quote="this rule does not exist"),
    )
    result = validate_issue(issue, file_diff, retrieved_rules=[], rulebook=RULEBOOK, precedents=[], repo_slug=None)
    assert result.__class__.__name__ == "RejectedIssue"
    assert result.reason == "rule_not_retrieved"


def test_fabricated_quote_on_a_real_retrieved_rule_is_rejected():
    file_diff = _flaskcart_001_diff()
    retrieved = [RuleMatch(rule_id="R3", match_reason="tag:delete", score=1)]
    issue = LLMIssue(
        line=20,
        type="rule_violation",
        severity="high",
        description="fabricated quote, real rule",
        citation=Citation(type="rule", reference="R3", quote="this exact sentence is not in R3's text"),
    )
    validated, rejected = validate_all(
        [issue], file_diff, retrieved, RULEBOOK, precedents=[], repo_slug="flaskcart"
    )
    assert validated == []
    assert rejected[0].reason == "quote_not_found"


def test_line_outside_diff_is_rejected():
    file_diff = _flaskcart_001_diff()
    issue = LLMIssue(
        line=999,
        type="defect_risk",
        severity="low",
        description="wrong line",
        citation=Citation(type="rule", reference="R3", quote="Any function"),
    )
    result = validate_issue(issue, file_diff, retrieved_rules=[], rulebook=RULEBOOK, precedents=[], repo_slug=None)
    assert result.reason == "line_out_of_range"


def test_unresolvable_code_citation_is_rejected():
    file_diff = _flaskcart_001_diff()
    issue = LLMIssue(
        line=20,
        type="defect_risk",
        severity="low",
        description="code citation to a symbol that doesn't exist",
        citation=Citation(type="code", reference="totally_made_up_function:12345", quote="anything"),
    )
    result = validate_issue(issue, file_diff, retrieved_rules=[], rulebook=RULEBOOK, precedents=[], repo_slug="flaskcart")
    assert result.reason == "citation_unresolvable"


def test_r1_citation_without_a_real_static_finding_is_rejected():
    # Reproduces a real eval false positive: the model cited R1 (always-consider,
    # trivially retrieved) with a verbatim quote of R1's own rule text, claiming
    # a variable was unused when it wasn't -- flake8 never actually flagged it.
    file_diff = _flaskcart_001_diff()
    retrieved = [RuleMatch(rule_id="R1", match_reason="always-consider", score=0)]
    issue = LLMIssue(
        line=20,
        type="style",
        severity="low",
        description="Variable 'x' is assigned but never used.",
        citation=Citation(
            type="rule",
            reference="R1",
            quote="local variables that are assigned but never used must be removed",
        ),
    )
    validated, rejected = validate_all(
        [issue], file_diff, retrieved, RULEBOOK, precedents=[], repo_slug="flaskcart", findings_in_diff=[]
    )
    assert validated == []
    assert rejected[0].reason == "rule_not_corroborated"


def test_r1_citation_with_a_real_matching_finding_is_accepted():
    file_diff = _flaskcart_001_diff()
    retrieved = [RuleMatch(rule_id="R1", match_reason="always-consider", score=0)]
    issue = LLMIssue(
        line=20,
        type="style",
        severity="low",
        description="Variable 'x' is assigned but never used.",
        citation=Citation(
            type="rule",
            reference="R1",
            quote="local variables that are assigned but never used must be removed",
        ),
    )
    real_finding = Finding(line=20, col=1, tool="flake8", code="F841", message="unused", severity="style", in_diff=True)
    validated, rejected = validate_all(
        [issue], file_diff, retrieved, RULEBOOK, precedents=[], repo_slug="flaskcart", findings_in_diff=[real_finding]
    )
    assert rejected == []
    assert len(validated) == 1


def test_quote_truncated_with_added_period_still_matches():
    # Reproduces a real eval false negative: R7's text continues "...input,
    # and must not invoke..." but the model quoted "...input." (added its own
    # period instead of copying the comma). The claim is still correct and
    # should survive; only a genuinely fabricated quote should be rejected.
    file_diff = _flaskcart_001_diff()
    retrieved = [RuleMatch(rule_id="R7", match_reason="tag:unsafe-call", score=1)]
    issue = LLMIssue(
        line=20,
        type="security_risk",
        severity="high",
        description="eval on untrusted input",
        citation=Citation(
            type="rule",
            reference="R7",
            quote="Code must not call eval, exec, or pickle.load on untrusted input.",
        ),
    )
    real_finding = Finding(line=20, col=1, tool="bandit", code="B307", message="eval", severity="medium", in_diff=True)
    validated, rejected = validate_all(
        [issue], file_diff, retrieved, RULEBOOK, precedents=[], repo_slug="flaskcart", findings_in_diff=[real_finding]
    )
    assert rejected == []
    assert len(validated) == 1


def test_genuinely_fabricated_quote_with_trailing_period_still_rejected():
    file_diff = _flaskcart_001_diff()
    retrieved = [RuleMatch(rule_id="R7", match_reason="tag:unsafe-call", score=1)]
    issue = LLMIssue(
        line=20,
        type="security_risk",
        severity="high",
        description="fabricated",
        citation=Citation(type="rule", reference="R7", quote="This sentence is entirely made up."),
    )
    real_finding = Finding(line=20, col=1, tool="bandit", code="B307", message="eval", severity="medium", in_diff=True)
    result = validate_issue(
        issue, file_diff, retrieved_rules=retrieved, rulebook=RULEBOOK, precedents=[], repo_slug="flaskcart",
        findings_in_diff=[real_finding],
    )
    assert result.reason == "quote_not_found"
