"""Wave 28 dry-run look fixes that live in CSS only (D-09, D-10)."""

import re

from _css import STATIC, overrides_css


def test_the_ranked_dialog_rank_column_keeps_room_for_two_digits_whatever_the_cell_padding():
    """D-09: a 3.25rem border-box column left 20px of content once the cell padding grew, and row 10 read "1…"."""
    rule = re.search(r"\.bw-top-rank\s*\{([^}]*)\}", overrides_css()).group(1)

    assert re.search(r"box-sizing:\s*content-box", rule)
    assert re.search(r"width:\s*1\.75rem", rule)


def test_the_redirects_actions_column_stays_on_the_card_edge():
    """D-10: at 1280px the table was 104px wider than its card and the actions were cut off at the right edge."""
    css = (STATIC / "css" / "pages" / "groups.css").read_text(encoding="utf-8")

    assert re.search(r"\.redirects-table th:last-child,\s*\.redirects-table td:last-child\s*\{[^}]*position:\s*sticky;[^}]*inset-inline-end:\s*0", css)
    narrow = css[css.index("@media (max-width: 1399.98px)") :]
    # FIX-DRY2-UI: Description gives way at 1280px (it hid the Services count under the sticky actions at 1440px otherwise).
    assert re.search(r"\.redirects-table td\.res-desc\s*\{\s*display:\s*none", narrow)
    assert re.search(r"\.redirects-table \.res-to \.res-clip\s*\{\s*max-width:\s*13rem", narrow)
