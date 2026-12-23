"""The news cards decode the remote feed's titles and excerpts to text without ever parsing them as markup."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from _ui_js_port34_driver import needs_dom, run_chunks  # noqa: E402

# jQuery's .html() leaves innerHTML for its parser as soon as a string holds <style, <script or <link.
CASES = {
    "<style></style><img src=x onerror=window.pwned=1>": "<style></style><img src=x onerror=window.pwned=1>",
    "<link rel=x><b>bold</b>": "<link rel=x><b>bold</b>",
    "Tom &amp; Jerry &#8211; 1 &lt; 2": "Tom & Jerry – 1 < 2",
}


@needs_dom
@pytest.mark.parametrize("raw", sorted(CASES))
def test_a_feed_title_and_excerpt_are_text(tmp_path, raw):
    spec = {
        "html": '<div id="data-news-container"></div><div id="data-news-container-home"></div>',
        "chunks": [["class News {", "\n}\n"]],
        "pre": 'const sessionStorage = { getItem: () => "set" }, bwFormatDateTime = (value) => value;',
        "call": """
            const post = JSON.parse(payload);
            new News((key) => key).render([post]);
            return [".card-title a", "p.card-text small, p.card-text:not(:has(small))", ".news-title", ".news-body"]
              .map((selector) => $(selector).first().text());
        """,
    }
    post = {"title": {"rendered": raw}, "excerpt": {"rendered": f"<p>{raw}</p>"}, "link": "https://www.bunkerweb.io/a", "date": ""}
    out = run_chunks(tmp_path, "../utils.js", spec, json.dumps(post))
    assert out["error"] is None
    assert out["result"] == [CASES[raw]] * 4
