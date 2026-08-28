from detective.analysis import analyze_file
from detective.diffing import structured_diff_from_seeded


def test_flake8_findings_match_hand_computed_expectation():
    sd = structured_diff_from_seeded(
        "flaskcart",
        "flaskcart-002",
        "bb41d689f9ed5da54792d45be4b5d08786a317a7",
        "719ed0b1b87cb4da921b2806db54dc039a9501a8",
    )
    f = sd.files[0]
    af = analyze_file(f.path, f.after_code, f.added_lines, f.context_lines)
    codes_in_diff = {(finding.code, finding.line) for finding in af.findings if finding.in_diff}
    assert ("F841", 35) in codes_in_diff
    assert ("E501", 35) in codes_in_diff
    assert af.parse_error is None


def test_bandit_flags_eval_usage_in_diff():
    sd = structured_diff_from_seeded(
        "notesapi",
        "notesapi-003",
        "735898070e7dc599e6c21b048c92026072c726b1",
        "25c6c84d99fb0e6668ce7c0a60ef32f83e2fee3f",
    )
    f = sd.files[0]
    af = analyze_file(f.path, f.after_code, f.added_lines, f.context_lines)
    bandit_findings = [x for x in af.findings if x.tool == "bandit" and x.in_diff]
    assert any(x.code == "B307" for x in bandit_findings)


def test_syntax_error_short_circuits_to_sole_finding():
    af = analyze_file("broken.py", "def f(:\n    pass\n", added_lines=[1], context_lines=[])
    assert af.parse_error == "syntax_error"
    assert len(af.findings) == 1
    assert af.findings[0].code == "E999"
