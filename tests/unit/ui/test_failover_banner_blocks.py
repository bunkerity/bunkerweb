"""The NGINX failover banner shows the stored per-host state as one block per instance (dev e990577fe, 3f55f3456).

`bw_metadata.failover_message` holds `{host: message}` rendered with a two-space indent on every continuation line. The banner used
to print it as one escaped paragraph: the storage indent showed, and the paragraph collapsed the line breaks of NGINX's multi-line
`nginx -t` output. It now draws one block per entry, one element per line, and keeps the breaks of text that is not in the stored
format (written by an older scheduler) with a class, because DOMPurify strips a `style` attribute from flash messages.
"""

import re
from datetime import datetime
from pathlib import Path

from test_before_request_env import _Data, _app, _metadata

OVERRIDES = Path(__file__).resolve().parents[3] / "src/ui/app/static/css/overrides"


def _banner(text):
    flashed = []
    application = _app(_metadata(failover=True, failover_message=text), _Data(LATEST_VERSION_LAST_CHECK=datetime.now().astimezone().isoformat()), flashed)
    application.before_request_funcs[None][0].__globals__["_list_log_files"] = lambda: {"main": [], "letsencrypt": []}
    response = application.test_client().get("/templates", environ_base={"REMOTE_ADDR": "127.0.0.1"}, headers={"User-Agent": "pytest"})
    assert response.status_code == 200, response.get_data(as_text=True)
    return next(content for _, content in flashed if "<h6" in content)


def test_a_per_instance_state_is_shown_one_block_per_instance_with_every_line():
    text = (
        "(scheduler) - The configuration could not be confirmed.\n  bw3:5000 - busy\n"
        "bw1 - config check failed: bad <script>x</script>\n  nginx: test failed\nbw2 - other"
    )
    message = _banner(text)
    assert message.count("<div class='mb-1'>") == 3, "one block per entry"
    for line in (
        "bw1 - config check failed: bad &lt;script&gt;x&lt;/script&gt;",
        "nginx: test failed",
        "(scheduler) - The configuration could not be confirmed.",
        "bw3:5000 - busy",
        "bw2 - other",
    ):
        assert f">{line}</span>" in message, line
    assert "<script>" not in message, "escaped"
    assert "  nginx" not in message, "the storage indent is not shown"


def test_an_earlier_unparseable_text_is_shown_as_it_is_and_keeps_its_line_breaks():
    message = _banner("bw1 - nginx: [emerg] bad directive\nin /etc/nginx/a.conf:3 <i>x</i>")
    assert "<p class='p-0 m-0 fst-italic flash-failover-message'>bw1 - nginx: [emerg] bad directive\nin /etc/nginx/a.conf:3 &lt;i&gt;x&lt;/i&gt;</p>" in message
    assert "<div class='mb-1'>" not in message


def test_an_earlier_entry_next_to_instance_entries_reads_naturally():
    message = _banner("(earlier) - old text\n  more old text\nbw1 - new")
    assert ">(earlier) - old text</span>" in message and ">more old text</span>" in message and ">bw1 - new</span>" in message


def test_the_class_that_keeps_line_breaks_is_styled():
    rule = re.search(r"\.flash-failover-message\s*\{([^}]*)\}", "".join(part.read_text(encoding="utf-8") for part in OVERRIDES.glob("*.css")))
    assert rule and "white-space: pre-line" in rule.group(1), "a class: DOMPurify strips the style attribute from flash messages"
