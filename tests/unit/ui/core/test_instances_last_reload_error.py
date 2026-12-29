"""BW-2896: the instances page shows the last reload error of each instance.

The scheduler stores `{instance: last refusal}` in `bw_metadata.failover_message` (`Database.record_reload_outcome`).
`InstancesUtils.get_instances(with_reload_errors=True)` reads it back once and hands each `Instance` its own entry;
the pseudo-entries `(scheduler)` and `(earlier)` are banner only. The other callers of `get_instances` (reload, ban,
ping) do not ask for it and must not pay an extra query.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from jinja2 import Environment

from app.models.instance import Instance, InstancesUtils
from reload_outcome import render_failover_message

NOW = datetime(2026, 12, 4, 12, 0, 0)
BASE = {"method": "scheduler", "type": "static", "creation_date": NOW, "last_seen": NOW, "listen_https": False, "https_port": 5443, "port": 5000}
UI = Path(__file__).resolve().parents[4] / "src" / "ui" / "app"
EN = json.loads((UI / "static" / "locales" / "en.json").read_text(encoding="utf-8"))
TEMPLATE = (UI / "templates" / "instances.html").read_text(encoding="utf-8")

REFUSAL = 'config check failed: nginx: [emerg] unknown directive "bogus" in /etc/nginx/a.conf:3\nnginx: configuration file test failed'


def make_db(hostnames, failover=True, failover_message=""):
    database = MagicMock()
    database.get_instances.return_value = [{"hostname": h, "name": h.upper(), "status": "up", "server_name": "bwapi", **BASE} for h in hostnames]
    database.get_metadata.return_value = {"failover": failover, "failover_message": failover_message}
    return database


def errors(database, **kwargs):
    return {i.hostname: i.last_reload_error for i in InstancesUtils(database).get_instances(**kwargs)}


def test_each_instance_gets_its_own_entry_and_the_others_stay_empty():
    database = make_db(["bw-1", "bw-2", "bw-3"], failover_message=render_failover_message({"bw-1": REFUSAL, "bw-3": "x"}))
    assert errors(database, with_reload_errors=True) == {"bw-1": REFUSAL, "bw-2": None, "bw-3": "x"}


@pytest.mark.parametrize(
    "db_hostname, stored_key",
    [("BW-1", "bw-1"), ("[::1]", "[::1]"), ("[FD00::1]", "[fd00::1]"), ("bw 1", "bw_1"), ("  bw-1 ", "bw-1")],
)
def test_the_lookup_normalizes_the_hostname_like_the_scheduler_store(db_hostname, stored_key):
    database = make_db([db_hostname], failover_message=render_failover_message({stored_key: REFUSAL}))
    assert errors(database, with_reload_errors=True) == {db_hostname: REFUSAL}


def test_the_scheduler_and_legacy_entries_are_not_attached_to_an_instance():
    text = render_failover_message({"(scheduler)": "retrying\nbw-1:5000 - busy", "(earlier)": "old text", "bw-1": REFUSAL})
    database = make_db(["bw-1", "bw-2"], failover_message=text)
    assert errors(database, with_reload_errors=True) == {"bw-1": REFUSAL, "bw-2": None}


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
    database = make_db(["bw-1"])
    database.get_metadata.return_value = metadata
    assert errors(database, with_reload_errors=True) == {"bw-1": None}


def test_a_metadata_read_that_raises_never_breaks_the_page():
    database = make_db(["bw-1"])
    database.get_metadata.side_effect = RuntimeError("db gone")
    assert errors(database, with_reload_errors=True) == {"bw-1": None}


def test_the_other_callers_do_not_read_the_metadata():
    database = make_db(["bw-1"], failover_message=render_failover_message({"bw-1": REFUSAL}))
    assert errors(database) == {"bw-1": None}
    InstancesUtils(database).get_instances(status="up")
    database.get_metadata.assert_not_called()


def test_the_instance_constructor_stays_positional_compatible():
    instance = Instance("bw-1", "bw-1", "ui", "failover", "static", NOW, NOW, None)
    assert instance.last_reload_error is None and instance.status == "failover"
    assert Instance("bw-1", "bw-1", "ui", "up", "static", NOW, NOW, None, "boom").last_reload_error == "boom"


# --- the template ----------------------------------------------------------------------------------------------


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


def test_the_header_and_the_failover_badge_fall_back_to_the_english_locale():
    header = re.search(r'<span data-i18n="table\.header\.last_reload_error">(.*?)</span>', TEMPLATE).group(1)
    assert header == EN["table"]["header"]["last_reload_error"]
    tooltip = re.search(r'data-bs-original-title="([^"]*)"\s+data-i18n="tooltip\.table\.instances\.last_reload_error"', TEMPLATE).group(1)
    assert EN["tooltip"]["table"]["instances"]["last_reload_error"].startswith("Last error the Instance gave")
    assert tooltip.startswith("The last error the Instance gave")
    # A row in failover falls into the template's `else` badge, titled from its status.
    assert "failover".title() == EN["status"]["failover"]


def test_the_default_column_preferences_know_the_new_column():
    from app.utils import COLUMNS_PREFERENCES_DEFAULTS

    assert COLUMNS_PREFERENCES_DEFAULTS["instances"]["9"] is True
    assert sorted(COLUMNS_PREFERENCES_DEFAULTS["instances"], key=int) == ["3", "4", "5", "6", "7", "8", "9"]
