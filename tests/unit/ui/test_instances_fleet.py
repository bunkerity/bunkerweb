"""Instances page: the Fleet cards and the reload/stop confirmation.

`fleet_summary` counts what the two Fleet cards draw (time since each instance last reported, and
how each one runs); the template renders them from that alone, with no client-side numbers.

The reload/stop task used to append its confirmation to `DATA["TO_FLASH"]` in memory. Any request
that re-read the shared file meanwhile (the loading page polls while the task runs) replaced that
list, so the success flash never reached the page. The task now writes every flash at once, after
the actions, together with the end of the task.
"""

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "src" / "ui"))

from app.i18n import LocaleThreadPoolExecutor, init_i18n  # noqa: E402
from app.models.ui_data import UIData  # noqa: E402

ROUTE_PATH = REPO / "src" / "ui" / "app" / "routes" / "instances.py"
TEMPLATES = REPO / "src" / "ui" / "app" / "templates"


def _import_route_module() -> ModuleType:
    dependencies = ModuleType("app.dependencies")
    for name in ("API_CLIENT", "BW_CONFIG", "BW_INSTANCES_UTILS", "CONFIG_TASKS_EXECUTOR", "DATA"):
        setattr(dependencies, name, Mock())
    # app.routes.utils imports qrcode, which the unit venv does not carry.
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    module_name = "app.routes._instances_test_fleet"
    spec = importlib.util.spec_from_file_location(module_name, ROUTE_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}):
        spec.loader.exec_module(module)
    return module


MODULE = _import_route_module()
NOW = datetime(2026, 11, 17, 12, 0, 0, tzinfo=timezone.utc)


def _row(type_="static", age=None, last_seen=None):
    return SimpleNamespace(type=type_, last_seen=last_seen if age is None else NOW - timedelta(seconds=age))


# --------------------------------------------------------------------------------------
# fleet_summary
# --------------------------------------------------------------------------------------
def test_last_seen_buckets_and_their_bounds():
    rows = [_row(age=0), _row(age=29), _row(age=30), _row(age=299), _row(age=300), _row(age=3599), _row(age=3600), _row(age=86400)]
    summary = MODULE.fleet_summary(rows, now=NOW)
    assert summary["seen"] == [("lt30", 2), ("lt5m", 2), ("lt1h", 2), ("gt1h", 2), ("never", 0)]
    assert summary["total"] == 8


def test_never_reported_unparsable_and_iso_string_timestamps():
    rows = [_row(last_seen=None), _row(last_seen="not a date"), _row(last_seen=(NOW - timedelta(seconds=10)).isoformat())]
    assert MODULE.fleet_summary(rows, now=NOW)["seen"] == [("lt30", 1), ("lt5m", 0), ("lt1h", 0), ("gt1h", 0), ("never", 2)]


def test_a_timestamp_slightly_in_the_future_counts_as_fresh():
    assert MODULE.fleet_summary([_row(age=-5)], now=NOW)["seen"][0] == ("lt30", 1)


def test_types_keep_the_table_order_and_fold_unknown_into_static():
    rows = [_row("pod"), _row("pod"), _row("container"), _row("static"), _row("something-new")]
    summary = MODULE.fleet_summary(rows, now=NOW)
    assert summary["types"] == [("container", 1), ("pod", 2), ("static", 2)]
    # Most common type; on a tie the first in table order.
    assert summary["top_type"] == "pod"
    assert MODULE.fleet_summary([_row("static"), _row("container")], now=NOW)["top_type"] == "container"


def test_no_instance_means_no_cards():
    assert MODULE.fleet_summary([], now=NOW)["total"] == 0


# --------------------------------------------------------------------------------------
# Template: the cards render the route's counts, and nothing without instances
# --------------------------------------------------------------------------------------
_STUBS = {
    "dashboard.html": "{% block page_head %}{% endblock %}{% block head %}{% endblock %}{% block content %}{% endblock %}{% block scripts %}{% endblock %}",
    "components/card.html": "{% macro card() %}<div class=\"card\">{{ kwargs.get('title_key', '') }}{{ caller() }}</div>{% endmacro %}",
    "components/table-toolbar.html": "{% macro table_toolbar() %}{{ kwargs and '' }}{{ caller() }}{% endmacro %}",
    "components/status.html": "{% macro status() %}{{ kwargs and '' }}{% endmacro %}",
    "components/page-head.html": "{% macro page_head() %}{{ kwargs and '' }}{{ caller() }}{% endmacro %}",
}


def _render(fleet):
    env = Environment(loader=ChoiceLoader([DictLoader(_STUBS), FileSystemLoader(TEMPLATES)]), autoescape=True)
    env.globals["_"] = lambda key, **variables: key + "".join(f"|{k}={v}" for k, v in sorted(variables.items()))
    env.globals["url_for"] = lambda endpoint, **kwargs: f"/{kwargs.get('filename', endpoint)}"
    env.globals["csrf_token"] = lambda: "token"
    env.globals["rtl_sheet"] = lambda path: path
    env.globals["is_ui_api_method"] = lambda method: True
    env.globals["is_enrollable_method"] = lambda method: True
    env.filters["to_iso"] = str
    context = {"instances": [], "fleet": fleet, "theme": "light", "is_readonly": False, "user_readonly": False}
    context.update(script_nonce="n", style_nonce="n", columns_preferences_defaults={})
    return env.get_template("instances.html").render(**context)


def test_the_fleet_cards_render_the_counts():
    rows = [_row("container", age=5), _row("container", age=5), _row("pod", age=600), _row("static", last_seen=None)]
    html = _render(MODULE.fleet_summary(rows, now=NOW))
    assert 'id="instances-fleet"' in html
    assert "instances.fleet.last_seen.within|total=4" in html
    # Headline: fresh instances, then the top type's share.
    assert '<span class="inst-fleet-val don-jose">2</span>' in html
    assert '<span class="inst-fleet-val don-jose">50%</span>' in html
    # One segment per non-empty bucket, sized by its count; "never" shows only when it has rows.
    assert 'class="is-seen-lt30" style="flex-grow: 2"' in html
    assert 'class="is-seen-lt1h" style="flex-grow: 1"' in html
    assert 'class="is-seen-lt5m"' not in html
    assert "instances.fleet.seen.never</span>" in html
    assert 'aria-label="instance.type.container: 2, instance.type.pod: 1, instance.type.static: 1"' in html


def test_no_never_bucket_and_no_cards_without_rows():
    html = _render(MODULE.fleet_summary([_row(age=1)], now=NOW))
    assert "instances.fleet.seen.never" not in html
    assert 'id="instances-fleet"' not in _render(MODULE.fleet_summary([], now=NOW))


# --------------------------------------------------------------------------------------
# Reload/stop confirmation survives a concurrent re-read of the shared state
# --------------------------------------------------------------------------------------
def test_the_reload_confirmation_survives_a_concurrent_reload_of_the_shared_state(tmp_path):
    app = Flask("bw_ui_instances_fleet_test", root_path=str(REPO / "src" / "ui"))
    app.config["SECRET_KEY"] = "test"
    init_i18n(app)
    app.add_url_rule("/loading", "loading", lambda: "")
    app.add_url_rule("/instances", "instances.instances_page", lambda: "")

    data = UIData(tmp_path / "ui_data.json")
    data["TO_FLASH"] = []
    executor = LocaleThreadPoolExecutor(max_workers=1)

    def reload():
        # The loading page polls while the task runs: its request re-reads the shared file.
        data.load_from_file()
        return "ok"

    instance = Mock()
    instance.reload.side_effect = reload
    try:
        with (
            patch.object(MODULE, "API_CLIENT", Mock(readonly=False)),
            patch.object(MODULE, "DATA", data),
            patch.object(MODULE, "submit_config_task", executor.submit),
            patch.object(MODULE, "is_readonly_request", lambda readonly: False),
            patch.object(MODULE.Instance, "from_hostname", lambda hostname, client: instance),
        ):
            with app.test_request_context("/instances/reload", method="POST", data={"instances": "bw-1,bw-2"}):
                MODULE.instances_action.__wrapped__("reload")
            executor.shutdown(wait=True)
    finally:
        executor.shutdown(wait=True)

    persisted = UIData(data.file_path)
    stored = [entry for entry in persisted["TO_FLASH"] if entry["type"] == "success"]
    assert len(stored) == 2, persisted
    assert persisted["RELOADING"] is False
