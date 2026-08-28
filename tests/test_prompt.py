from detective.models import FileDiff, Precedent, RulebookEntry
from detective.prompt import build_user_prompt, effective_changed_lines

RULE = RulebookEntry(
    rule_id="R3",
    title="t",
    tags=["delete"],
    linter_codes=[],
    text="Any function that modifies shared state must check key existence before acting on it.",
    rationale="r",
    example_bad="del cart[key]",
    example_good="if key not in cart:\n    return False\ndel cart[key]",
)


def _file_diff(added, context, after_code):
    return FileDiff(
        path="app.py",
        change_type="modified",
        added_lines=added,
        removed_lines=[],
        context_lines=context,
        before_code=None,
        after_code=after_code,
        hunk_header=None,
        enclosing_symbol="delete_item",
    )


def test_effective_changed_lines_falls_back_to_context_on_pure_deletion():
    fd = _file_diff([], [17, 18, 19, 20], "def delete_item(cart, key):\n    del cart[key]\n")
    assert effective_changed_lines(fd) == [17, 18, 19, 20]


def test_prompt_includes_rule_and_marks_gutter():
    fd = _file_diff([5], [4, 6], "def f():\n    pass\n\n\ndef delete_item(cart, key):\n")
    ap = build_user_prompt(fd, [], [RULE], [])
    assert "R3" in ap.text
    assert "> 5:" in ap.text
    assert ap.reductions_applied == []


def test_token_budget_drops_second_precedent_first():
    long_snippet = "\n".join(f"    line_{i} = {i}" for i in range(200))
    p1 = Precedent(symbol="a", path="app.py", line_start=1, line_end=200, snippet=long_snippet, match_reason="x")
    p2 = Precedent(symbol="b", path="app.py", line_start=1, line_end=200, snippet=long_snippet, match_reason="y")
    fd = _file_diff([5], [4, 6], "def delete_item(cart, key):\n    del cart[key]\n")
    ap = build_user_prompt(fd, [], [RULE], [p1, p2], max_tokens=200)
    assert "dropped precedent 2" in ap.reductions_applied
    assert ap.prompt_tokens_est <= 200 or len(ap.reductions_applied) > 1
