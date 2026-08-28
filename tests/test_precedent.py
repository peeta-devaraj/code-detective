from detective.diffing import structured_diff_from_seeded
from detective.precedent import retrieve_precedents


def test_delete_item_precedent_finds_remove_item():
    sd = structured_diff_from_seeded(
        "flaskcart",
        "flaskcart-001",
        "5bb73c81833a733dace0db1edd155e115e4cf6eb",
        "902d0ecc091f0ea274736e9c8ba8b5b22037e57f",
    )
    f = sd.files[0]
    precedents = retrieve_precedents("flaskcart", f.path, "delete_item", f.after_code)
    symbols = [p.symbol for p in precedents]
    assert "remove_item" in symbols


def test_no_symbol_returns_empty():
    assert retrieve_precedents("flaskcart", "app.py", None, "x = 1") == []


def test_unknown_repo_returns_empty():
    assert retrieve_precedents("does-not-exist", "app.py", "foo", "def foo(): pass") == []
