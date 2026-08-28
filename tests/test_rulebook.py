from detective.rulebook import load_rulebook, retrieve_rules

RULEBOOK = load_rulebook()


def _top_ids(code_text: str, symbol: str | None = None, finding_codes=None):
    return [r.rule_id for r in retrieve_rules(finding_codes or [], code_text, symbol, RULEBOOK)]


def test_r1_triggers_on_e501_or_f841_linter_code():
    assert "R1" in _top_ids("total = 1", finding_codes=["F841"])
    assert "R1" in _top_ids("total = 1", finding_codes=["E501"])


def test_r2_triggers_on_validation_token():
    assert "R2" in _top_ids("def apply_discount(price, percent):\n    return price")


def test_r3_triggers_on_delete_token_via_alias():
    assert "R3" in _top_ids("del cart[key]\n    return True")


def test_r4_triggers_on_bare_except_linter_code():
    assert "R4" in _top_ids("except: pass", finding_codes=["E722"])


def test_r5_triggers_on_mutable_default_linter_code():
    assert "R5" in _top_ids("def f(tags=[]): pass", finding_codes=["B006"])


def test_r6_triggers_on_range_loop_token():
    assert "R6" in _top_ids("for i in range(10):\n    total += items[i]")


def test_r7_triggers_on_eval_token_via_alias():
    assert "R7" in _top_ids("result = eval(expression)")


def test_r8_triggers_on_open_token_via_alias():
    assert "R8" in _top_ids("f = open(path, 'w')\nf.close()")


def test_never_returns_empty_rule_set():
    matches = retrieve_rules([], "xyz totally unrelated tokens qwerty", None, RULEBOOK)
    assert len(matches) >= 1
    assert all(m.match_reason == "always-consider (no other rule scored)" for m in matches)
