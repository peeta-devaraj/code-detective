from detective.diffing import structured_diff_from_pasted, structured_diff_from_seeded


def test_added_lines_correct_on_hunk_that_changes_line_count():
    # flaskcart-002 net-adds one line (+1 line inside checkout_total): the hunk's
    # source and target line counts differ, which is exactly the case that broke
    # naive "count lines from hunk start" line-number math (see C4 in the context doc).
    sd = structured_diff_from_seeded(
        "flaskcart",
        "flaskcart-002",
        "bb41d689f9ed5da54792d45be4b5d08786a317a7",
        "719ed0b1b87cb4da921b2806db54dc039a9501a8",
    )
    f = sd.files[0]
    assert f.added_lines == [35]
    assert f.removed_lines == []
    assert f.enclosing_symbol == "checkout_total"
    after_lines = f.after_code.splitlines()
    assert "debug_snapshot" in after_lines[34]  # 0-indexed access to post-change line 35


def test_pure_deletion_hunk_has_empty_added_lines_but_flags_context():
    # flaskcart-001 removes the existence check; nothing is added, so the flagged
    # statement (del cart[key]) surfaces only in context_lines.
    sd = structured_diff_from_seeded(
        "flaskcart",
        "flaskcart-001",
        "5bb73c81833a733dace0db1edd155e115e4cf6eb",
        "902d0ecc091f0ea274736e9c8ba8b5b22037e57f",
    )
    f = sd.files[0]
    assert f.added_lines == []
    assert 20 in f.context_lines
    after_lines = f.after_code.splitlines()
    assert "del cart[key]" in after_lines[19]


def test_pasted_bare_snippet_becomes_new_file():
    sd = structured_diff_from_pasted("def foo():\n    return 1\n")
    f = sd.files[0]
    assert f.change_type == "pasted_snippet"
    assert f.before_code is None
    assert f.added_lines == [1, 2]


def test_pasted_unified_diff_against_known_repo_reconstructs_after_code():
    raw_diff = (
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -19,4 +19,2 @@ def delete_item(cart, key):\n"
        " def delete_item(cart, key):\n"
        "-    if key not in cart:\n"
        "-        return False\n"
        "     del cart[key]\n"
        "     return True\n"
    )
    sd = structured_diff_from_pasted(raw_diff)
    f = sd.files[0]
    assert f.change_type == "modified"
    assert f.before_code is not None
    assert "del cart[key]" in f.after_code
