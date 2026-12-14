"""The instances page shows the last reload error of each instance (dev 6fa3f7f99, BW-2896).

The reload paths store `{instance: last refusal}` in `bw_metadata.failover_message` (`Database.record_reload_outcome`).
`InstancesUtils.get_instances(with_reload_errors=True)` reads it back once, through the API client, and hands each `Instance` its
own entry; the pseudo-entries `(scheduler)`, `(earlier)` and `(omitted)` are banner only. The other callers of `get_instances`
(reload, ban, ping) do not ask for it and must not pay an extra call.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from jinja2 import Environment

from app.api_client import ApiUnavailableError
from app.models.instance import Instance, InstancesUtils
from reload_outcome import render_failover_message
from test_instances_fleet import MODULE

NOW = datetime(2026, 12, 4, 12, 0, 0)
BASE = {
    "method": "scheduler",
    "type": "static",
    "creation_date": "2026-12-04T12:00:00",
    "last_seen": "2026-12-04T12:00:00",
    "listen_https": False,
    "https_port": 5443,
    "port": 5000,
}
UI = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
EN = json.loads((UI / "static" / "locales" / "en.json").read_text(encoding="utf-8"))
TEMPLATE = (UI / "templates" / "instances.html").read_text(encoding="utf-8")
SCRIPT = (UI / "static" / "js" / "pages" / "instances.js").read_text(encoding="utf-8")

REFUSAL = 'config check failed: nginx: [emerg] unknown directive "bogus" in /etc/nginx/a.conf:3\nnginx: configuration file test failed'


def make_client(hostnames, failover=True, failover_message=""):
    client = MagicMock()
    client.get_instances.return_value = [{"hostname": h, "name": h.upper(), "status": "up", "server_name": "bwapi", **BASE} for h in hostnames]
    client.get_metadata.return_value = {"failover": failover, "failover_message": failover_message}
    return client


def errors(client, **kwargs):
    return {i.hostname: i.last_reload_error for i in InstancesUtils(api_client=client).get_instances(**kwargs)}


def test_each_instance_gets_its_own_entry_and_the_others_stay_empty():
    client = make_client(["bw-1", "bw-2", "bw-3"], failover_message=render_failover_message({"bw-1": REFUSAL, "bw-3": "x"}))
    assert errors(client, with_reload_errors=True) == {"bw-1": REFUSAL, "bw-2": None, "bw-3": "x"}


@pytest.mark.parametrize(
    "db_hostname, stored_key",
    [("BW-1", "bw-1"), ("[::1]", "[::1]"), ("[FD00::1]", "[fd00::1]"), ("bw 1", "bw_1"), ("  bw-1 ", "bw-1")],
)
def test_the_lookup_normalizes_the_hostname_like_the_store(db_hostname, stored_key):
    client = make_client([db_hostname], failover_message=render_failover_message({stored_key: REFUSAL}))
    assert errors(client, with_reload_errors=True) == {db_hostname: REFUSAL}


def test_the_scheduler_earlier_and_omitted_entries_are_not_attached_to_an_instance():
    text = render_failover_message(
        {"(scheduler)": "retrying\nbw-1:5000 - busy", "(earlier)": "old text", "(omitted)": "3 more instance(s) not listed", "bw-1": REFUSAL}
    )
    client = make_client(["bw-1", "bw-2"], failover_message=text)
    assert errors(client, with_reload_errors=True) == {"bw-1": REFUSAL, "bw-2": None}


@pytest.mark.parametrize(
    "metadata",
    [
        {"failover": False, "failover_message": "bw-1 - stale text under a cleared flag"},
        {"failover": True, "failover_message": ""},
        {"failover": True, "failover_message": "bw-1 - first\nunindented second line: not the stored format"},
        {"failover": True, "failover_message": None},
        "database busy",
        None,
    ],
)
def test_no_entry_when_the_state_is_clear_unparseable_or_unreadable(metadata):
    client = make_client(["bw-1"])
    client.get_metadata.return_value = metadata
    assert errors(client, with_reload_errors=True) == {"bw-1": None}


def test_a_metadata_read_that_fails_never_breaks_the_page():
    client = make_client(["bw-1"])
    client.get_metadata.side_effect = ApiUnavailableError("api gone")
    assert errors(client, with_reload_errors=True) == {"bw-1": None}
    client.get_metadata.side_effect = RuntimeError("boom")
    assert errors(client, with_reload_errors=True) == {"bw-1": None}


def test_the_other_callers_do_not_read_the_metadata():
    client = make_client(["bw-1"], failover_message=render_failover_message({"bw-1": REFUSAL}))
    assert errors(client) == {"bw-1": None}
    InstancesUtils(api_client=client).get_instances(status="up")
    client.get_metadata.assert_not_called()


def test_the_instance_constructor_stays_positional_compatible():
    instance = Instance("bw-1", "bw-1", "ui", "failover", "static", NOW, NOW, None)
    assert instance.last_reload_error is None and instance.status == "failover"
    assert Instance("bw-1", "bw-1", "ui", "up", "static", NOW, NOW, None, last_reload_error="boom").last_reload_error == "boom"


def test_only_the_instances_page_asks_for_the_errors():
    utils = MagicMock()
    utils.get_instances.return_value = []
    with (
        patch.object(MODULE, "BW_INSTANCES_UTILS", utils),
        patch.object(MODULE, "render_template", lambda *_, **__: ""),
        patch.object(MODULE, "take_form_retry", lambda: None),
    ):
        MODULE.instances_page.__wrapped__()
    utils.get_instances.assert_called_once_with(with_reload_errors=True)


# --- the template, the script and the column defaults ------------------------------------------------------------


def cell_template():
    cell = re.search(r'<td id="last-reload-error-.*?</td>', TEMPLATE, re.S).group(0)
    return Environment(autoescape=True).from_string(cell)


def test_the_cell_renders_one_escaped_line_per_div_and_nothing_for_a_healthy_instance():
    tpl = cell_template()
    html = tpl.render(instance=SimpleNamespace(hostname="bw-1", last_reload_error="bad <script>alert(1)</script>\n\nsecond line\nnginx: test failed"))
    assert 'id="last-reload-error-bw-1"' in html and 'class="instance-last-reload-error"' in html
    assert html.count("<div>") == 3
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html and "<script>" not in html
    assert "<div>second line</div>" in html and "<div>nginx: test failed</div>" in html
    empty = tpl.render(instance=SimpleNamespace(hostname="bw-2", last_reload_error=None))
    assert "<div>" not in empty and 'id="last-reload-error-bw-2"' in empty


def test_the_header_cell_sits_before_the_actions_and_is_translated():
    headers = re.findall(r"<th\b.*?</th>", TEMPLATE, re.S)
    assert 'table.header.last_reload_error")' in headers[-2] and "table.header.actions" in headers[-1]
    assert len(headers) == len(re.findall(r"<td\b", TEMPLATE.split("<tbody>")[1].split("</tr>")[0])), "one cell per header"
    assert EN["table"]["header"]["last_reload_error"] == "Last reload error"
    assert EN["tooltip"]["table"]["instances"]["last_reload_error"].startswith("Last error the Instance gave")


def test_the_column_is_visible_by_default_and_the_script_lets_the_user_toggle_it():
    from app.utils import COLUMNS_PREFERENCES_DEFAULTS

    assert COLUMNS_PREFERENCES_DEFAULTS["instances"]["9"] is True
    assert sorted(COLUMNS_PREFERENCES_DEFAULTS["instances"], key=int) == ["3", "4", "5", "6", "7", "8", "9"]
    assert "columnVisibilityCondition: (column) => column > 2 && column < 10," in SCRIPT
